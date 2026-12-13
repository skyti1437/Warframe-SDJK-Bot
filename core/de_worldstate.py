# -*- coding: utf-8 -*-
"""DE 官方世界状态适配层。

直接解析 https://api.warframe.com/cdn/worldState.php 的原始 JSON，
产出与 warframestat.us 同构的归一化结构，供 formatters / push 消费。

优点：无第三方中转、无 Cloudflare 拦截、单次请求即得全量数据。
限制：该端点为 PC 世界状态（ps/xb/sw 平台数据与 PC 一致或近似）；
赤毒/仲裁（10o.io）与钢铁之路轮换不包含在内，相关指令自动降级。

翻译数据来自 wfcd/warframe-worldstate-data（core/data/de/）。
"""

from __future__ import annotations

import json
import math
import re
import sys
import threading
import time
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from functools import lru_cache, wraps
from pathlib import Path
from typing import Any, Callable, Optional

from . import drops, i18n, paths
from .game_terms import game_label, language_term, term
from .ui_messages import ui

DATA_DIR = Path(__file__).resolve().parent / "data" / "de"

# ---------------------------------------------------------------------------
# 静态数据表（进程级缓存）
# ---------------------------------------------------------------------------


# v1.3.1 国际服英文：同一张逻辑表的英文版文件。值为 None 表示英文模式下该表不用
# （中文补充表 / 以英文为键的「英→中」对照表，查不到时代码会回落到英文原文）。
_EN_TABLE = {
    "languages_zh.json": "languages_en.json",
    "nodes_zh.json": "nodes_en.json",
    "mission_types_zh.json": "mission_types_en.json",
    "challenges_zh.json": "challenges_en.json",
    "bounty_jobs_zh.json": "bounty_jobs_en.json",
    "name_zh.json": "name_en.json",
    "factionsData.json": "factionsData_en.json",
    "zh_ext.json": None,
    "name_zh_wfcd.json": None,
    "events_zh.json": None,
    "conclave_zh.json": None,
    "nightwave_zh.json": None,
}


def _load(name: str) -> Any:
    """按当前显示语言取静态表：英文模式下换成同一逻辑表的英文版（见 ``_EN_TABLE``）。"""
    if i18n.is_en() and name in _EN_TABLE:
        en_name = _EN_TABLE[name]
        return _load_file(en_name) if en_name else {}
    return _load_file(name)


_PATH_TABLES = frozenset({"languages_zh.json", "languages_en.json", "name_zh.json", "name_en.json"})


@lru_cache(maxsize=None)
def _file_reader(name: str):
    # 每个文件只保留当前一代。四张大表共用路径字符串，译文仍各自独立。
    lock = threading.Lock()

    @lru_cache(maxsize=1)
    def cached(path: Path, stamp):
        try:
            table = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if name in _PATH_TABLES:
            return (
                {sys.intern(key): value for key, value in table.items()}
                if isinstance(table, dict)
                else {}
            )
        return table

    def read(path, stamp):
        with lock:
            return cached(path, stamp)

    return read


def _table_version(name, root):
    if name not in _PATH_TABLES:
        return name, DATA_DIR / name, None
    path = paths.read_path(f"de/{name}", root=root)
    try:
        stat = path.stat()
    except OSError:
        return name, path, None
    return name, path, (stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_size)


def _load_file(name: str) -> Any:
    """静态表分别缓存，中英文路径表按实际文件和版本热更新。"""
    _, path, stamp = _table_version(name, paths.run_dir())
    return _file_reader(name)(path, stamp)


_load_file.cache_clear = _load.cache_clear = _file_reader.cache_clear
_load_file.cache_info = _load.cache_info = _file_reader.cache_info


def path_table_index(*names: str, localized: bool = False):
    """双语反查与卡面索引跟随源文件换代，逻辑表另按当前显示语言选源。"""

    def decorate(build):
        lock = threading.Lock()

        @lru_cache(maxsize=2 if localized else 1)
        def cached(versions):
            return build(*(_file_reader(name)(path, stamp) for name, path, stamp in versions))

        @wraps(build)
        def get():
            selected = (_EN_TABLE.get(n, n) for n in names) if localized and i18n.is_en() else names
            with lock:
                root = paths.run_dir()
                return cached(tuple(_table_version(n, root) for n in selected if n))

        def clear():
            with lock:
                cached.cache_clear()

        get.cache_clear, get.cache_info = clear, cached.cache_info
        return get

    return decorate


# ExportRegions 的索引与 ExportFactions 的旧索引在 10、11 处不同。
_REGION_ENEMIES = {
    0: "Grineer",
    1: "Corpus",
    2: "Infested",
    3: "Orokin",
    5: "Sentient",
    7: "The Murmur",
    8: "Scaldra",
    9: "Techrot",
    10: "Sump Dazannah",
    11: "Fornax Drowners",
    12: "Duviri",
}


def sol_node(key: str) -> dict:
    row = (_load("solNodes.json") or {}).get(key) or {}
    if not row.get("enemy"):
        index = nodes_zh().get(key, {}).get("factionIndex")
        if enemy := _REGION_ENEMIES.get(index):
            return {**row, "enemy": enemy}
    return row


def nodes_zh() -> dict:
    """DE 官方中文节点表：``uniqueName -> {"name", "system"}``。"""
    return _load("nodes_zh.json") or {}


@path_table_index("nodes_en.json", "nodes_zh.json")
def node_display_keys(english, chinese) -> dict[str, str]:
    """按官方中英全名和星区反查节点键。"""
    out = {}
    english, chinese = english or {}, chinese or {}
    for key in dict.fromkeys((*english, *chinese)):
        rows = [t.get(key) or {} for t in (english, chinese)]
        systems = {r.get("system") for r in rows}
        if "Eris Mortem" in systems:
            systems.update(("Eris", "阋神星"))
        for row in rows:
            if name := row.get("name"):
                for system in systems:
                    if system:
                        out.setdefault(f"{name} ({system})".casefold(), key)
    return out


# 缓存与源表同寿命。_load 清缓存后换表，下一次查询重建索引。
_SOL_NODE_INDEX: tuple[dict, dict[str, str], dict[tuple[str, str], str]] | None = None


def _sol_node_index(table: dict) -> tuple[dict, dict[str, str], dict[tuple[str, str], str]] | None:
    global _SOL_NODE_INDEX
    cached = _SOL_NODE_INDEX
    if cached is not None and cached[0] is table:
        return cached
    first_by_name: dict[str, str] = {}
    first_by_planet: dict[tuple[str, str], str] = {}
    for key, info in table.items():
        if not isinstance(info, dict):
            continue
        value = info.get("value") or ""
        if not isinstance(value, str):
            # 坏表保留旧扫描行为，包括在遇到坏项之前已经精确命中的查询。
            return None
        head, _, tail = value.strip().lower().partition("(")
        name = head.strip()
        first_by_name.setdefault(name, key)
        first_by_planet.setdefault((name, tail.rstrip(")").strip()), key)
    cached = (table, first_by_name, first_by_planet)
    _SOL_NODE_INDEX = cached
    return cached


def _node_label_key(value: str) -> str:
    return " ".join(value.casefold().replace("-", " ").split())


@path_table_index("nodes_en.json", "nodes_zh.json", "solNodes.json")
def _source_node_keys(english, chinese, legacy):
    names = {}
    for key, row in english.items():
        names.setdefault((_node_label_key(row["name"]), row["system"].casefold()), key)
        if local := chinese.get(key, {}).get("name"):
            names.setdefault((_node_label_key(local), row["system"].casefold()), key)
    for key, row in legacy.items():
        value = row.get("value") or ""
        match = _PLANET_RE.search(value)
        if match:
            system = _REGION_ALIASES.get(match[1], match[1]).casefold()
            names.setdefault((_node_label_key(value[: match.start()]), system), key)
    return names


def source_node_key(node: str, region: str) -> str:
    """掉落来源仅接受同节点同星区的绑定。"""
    return _source_node_keys().get(
        (_node_label_key(node), _REGION_ALIASES.get(region, region).casefold()), ""
    )


def node_key_of(mission: str, planet: str) -> str:
    """按「任务名 + 星球」反查节点 key，用于接外部静态表（如结合目标）。

    ``solNodes.json`` 的 value 形如 ``Tikal (Earth)``，据此与联合目标表里
    的 ``{"mission": "Tikal", "planet": "Earth"}`` 对齐。

    Args:
        mission: 节点英文名，如 ``Tikal``。
        planet: 星球英文名，如 ``Earth``。

    Returns:
        节点 key（如 ``ClanNode3``）；查不到时返回空串。
    """
    if not mission:
        return ""
    want_node = _PLANET_RE.sub("", mission).strip().lower()  # 去掉 "(Unconfirmed)" 之类注解
    want_node = want_node.replace("-", " ")  # E-Prime == E Prime
    want_planet = (planet or "").strip().lower()
    if want_planet == "eris mortem":
        want_planet = "eris"
    table = _load("solNodes.json") or {}
    indexed = _sol_node_index(table)
    if indexed is not None:
        _, first_by_name, first_by_planet = indexed
        return first_by_planet.get((want_node, want_planet), first_by_name.get(want_node, ""))
    hits: list[str] = []
    for key, info in table.items():
        if not isinstance(info, dict):
            continue
        value = (info.get("value") or "").strip().lower()
        head, _, tail = value.partition("(")
        if head.strip() != want_node:
            continue
        hits.append(key)
        if tail.rstrip(")").strip() == want_planet:
            return key
    return hits[0] if hits else ""


def mission_type(key: str) -> str:
    """任务类型 code（``MT_SURVIVAL``）或英文名 -> 官方简中。

    优先用 ``mission_types_zh.json``（由 DE ExportMissionTypes + 官方简中词表生成），
    它才是游戏内显示的那一套；旧表 ``missionTypes.json`` 是英文原值，仅作兜底。
    """
    localized = term(key, "name").text if i18n.locale_view() and key.startswith("MT_") else ""
    zh = localized or (_load("mission_types_zh.json") or {}).get(key)
    if zh:
        return zh
    v = (_load("missionTypes.json") or {}).get(key)
    if isinstance(v, dict):
        return v.get("value", key)
    return v or key


def _mission_type_by_name() -> dict[str, str]:
    return __mission_type_by_name_for(i18n.current_lang())


@lru_cache(maxsize=2)
def __mission_type_by_name_for(_lang: str) -> dict[str, str]:
    """英文任务类型名（小写）-> 官方简中。

    由两张官方表拼出：``missionTypes.json``（``MT_*`` -> 英文名）反查代码，
    再取 ``mission_types_zh.json``（``MT_*`` -> 官方简中）。
    例：``assassination`` -> ``MT_ASSASSINATION`` -> **刺杀**。
    """
    en = _load("missionTypes.json") or {}
    zh = _load("mission_types_zh.json") or {}
    out: dict[str, str] = {}
    for code, rec in en.items():
        name = rec.get("value") if isinstance(rec, dict) else rec
        if isinstance(name, str) and name and code in zh:
            out.setdefault(name.strip().lower(), zh[code])
    return out


_MISSION_NAME_ALIAS = {
    "exterminate": "MT_EXTERMINATION",
    "assassinate": "MT_ASSASSINATION",
}


def mission_type_display(name: str, *, official_en="") -> str:
    """从官方任务类型（可能已本地化）复原同一任务的稳定代码。"""
    if name.startswith("MT_"):
        return term(name, "name", official_en=official_en).display()
    view = i18n.locale_view()
    if not view:
        return name
    norm = name.casefold().strip()
    key = _mission_code_by_name().get(norm) or _MISSION_NAME_ALIAS.get(norm)
    if key:
        return term(key, "name", official_en=official_en).display()
    for (namespace, code), fields in view.terms.items():
        if namespace == "mission" and (source := fields.get("name")):
            if norm in {text.casefold() for text in view.term_values[source][::2]}:
                return term(code, "name", official_en=official_en).display()
    return official_en or ui("term.missing")


def mission_type_zh_by_name(name: str) -> str:
    """英文任务类型名 -> 官方简中（查不到返回空串，调用方自己兜底）。"""
    return _mission_type_by_name().get((name or "").strip().lower(), "")


def fissure_tier(modifier: str) -> tuple[str, int]:
    """VoidT1..T6 -> ("Lith", 1) 等；未知返回原文与 0。"""
    m = re.match(r"VoidT(\d)", modifier or "")
    table = {
        "1": ("Lith", 1),
        "2": ("Meso", 2),
        "3": ("Neo", 3),
        "4": ("Axi", 4),
        "5": ("Requiem", 5),
        "6": ("Omnia", 6),
    }
    if m and m.group(1) in table:
        return table[m.group(1)]
    return (modifier or "?", 0)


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


_STRIP_STORE = re.compile(r"/StoreItems(?=/)", re.I)
# 纯现金资产：/Lotus/StoreItems/Types/PickUps/Credits/50000Credits -> 50000 现金
_CREDIT_PATH = re.compile(r"^(\d[\d,]*)\s*Credits?$", re.I)
# Prime 重生（Varzia）组合包：资产名 MPVBansheePrimeSinglePack -> 语言键
#   /Lotus/Language/PrimePacks/MPVBansheeSinglePackName
# （DE 在语言键里去掉了 "Prime" 中缀，必须显式还原，否则这些包会被整条跳过）
_PRIME_PACK_RE = re.compile(r"^(MPV)(.+?)(Prime)?(SinglePack|DualPack)$")
# DE ExportBundles 的 name 绑定。部分包装路径与语言键分属不同命名空间。
_PRIME_PACK_KEYS = {
    "MPVIctusPrimeSentAccessories": "PrimePacks/MPVIctusPrimeSentinelName",
    "MPVVayasPrimeAccessories": "PrimeStore/MPVVayasPrimeAccessoriesName",
    "MPVAviaPrimeArmorSet": "Primes/MPVPrimeAviaArmorName",
    "MPVVervSentrexSentAccessories": "PrimePacks/MPVVervSentrexSentinelName",
    "PrimeColorPackA": "Bundles/PrimeColorPackAName",
    "MPVIridosArmorSet": "PrimeStore/MPVIridosArmorSetName",
    "MPVVoidTraceBundle": "PrimeStore/MPVVoidTraceBundleName",
}


def _prime_pack_name(path: str) -> Optional[str]:
    tail = (path or "").rstrip("/").rsplit("/", 1)[-1]
    if tail and "/packages/" in path.casefold() and (key := _PRIME_PACK_KEYS.get(tail)):
        if name := language_text_zh(f"/Lotus/Language/{key}"):
            return name
    if not tail.startswith("MPV"):
        return None
    cands = [tail, tail.replace("Prime", "")]
    m = _PRIME_PACK_RE.match(tail)
    if m:
        cands.insert(0, f"{m.group(1)}{m.group(2)}{m.group(4)}")
    keys = [f"/Lotus/Language/PrimePacks/{c}{suf}" for c in cands for suf in ("Name", "")]
    if i18n.is_en():
        hits = [language_term(key) for key in dict.fromkeys(keys)]
        for lang in dict.fromkeys((i18n.current_lang(), "en")):
            if hit := next((hit for hit in hits if hit.resolved_locale == lang), None):
                return _clean_lang_text(hit.text)
        return None
    return next((hit for key in keys if (hit := language_text_zh(key))), None)


# ★ 手工译名补漏：DE 导出表里确实没有的字符串（2026-09-18 起逐条登记）。
#   在已登记的完整资产路径上匹配，对 /StoreItems 前缀变体免疫。
#   放在官方词库之后、英文回退之前 —— DE 将来在导出里补了官方译名，
#   官方值会自动优先，这里的条目自然让位（留着不碍事）。
MANUAL_ITEM_NAMES = {
    # Inaros 之沙任务蓝图：官方任务键 /lotus/types/keys/mummyquest/
    # mummyquestkeychain 译「Inaros 之沙」（name_zh.json），但蓝图本身
    # （MummyQuestKeyBlueprint）不在任何导出表 → 奸商卡曾显示英文原名。
    "mummyquestkeyblueprint": "Inaros 之沙蓝图",
}
# 英文模式的同一批手工名（DE 英文导出同样没有该蓝图条目）
MANUAL_ITEM_NAMES_EN = {
    "mummyquestkeyblueprint": "Sands of Inaros Blueprint",
}


def item_name_opt(path: str) -> Optional[str]:
    """DE 资产路径 -> 中文/英文名；词库无覆盖时返回 None（不编造）。"""
    return item_name_opt_ex(path)[0]


# 「蓝图」类资产：DE 官方词表**只有基名**、没有「…Blueprint」这一条
# （实测 `OrokinCatalystBlueprint` / `OrokinReactorBlueprint` 在本地 36k、
#  zh_ext 7,471、18MB 全量 140,264 三处全查无；`/Lotus/Language/Items/OrokinCatalyst`
#  = 奥罗金催化剂 则是有的）。按维护者 2026-09-27 裁定：官方基名 + 「蓝图」**合成**，
#  并在卡面注脚标明是合成译名 —— 「官方没有的写法 ≠ 不存在的东西」，
#  但也不许把合成结果冒充游戏内原文。
_ITEM_BLUEPRINT_MARK = "Blueprint"
_ITEM_BLUEPRINT_SUFFIX = "蓝图"
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def credits_text(amount: int) -> str:
    """现金数额：``50,000 现金`` / ``50,000 Credits``。"""
    from .formatters import format_currency

    return format_currency("credits", amount)


def _blueprint_synth(path: str) -> Optional[str]:
    """``…Blueprint`` 资产 -> 官方基名 + 「蓝图」；基名拿不到官方中文时返回 None。

    基名查的是**官方语言表**（4 个卡面命名空间 × 尾段归一化），不是资产名表 ——
    资产树是 `/Lotus/Types/Recipes/Components/OrokinCatalyst`，语言键却在
    `/Lotus/Language/Items/OrokinCatalyst`，两边路径对不上，只能按尾段找。
    只接受**官方中文**基名：英文基名（如 `Orokin Catalyst`）拼上「蓝图」是硬编。
    """
    base = path[: -len(_ITEM_BLUEPRINT_MARK)]
    tail = base.rstrip("/").rsplit("/", 1)[-1]
    if not tail:
        return None
    suffix = ui("item.blueprint_suffix")
    _key, zh = _card_lang_by_tail(tail)
    if zh:
        return zh + suffix
    # 语言表没覆盖时再看本地物品词表（中文模式要求是中文；英文模式下官方英文基名即可）
    name = _item_name_raw(base)
    if name and (i18n.is_en() or _CJK_RE.search(name)):
        return name + suffix
    return None


def warframe_blueprint(path: str, *, lookup=True) -> Optional[str]:
    """总图缺键时按同系列部件反查战甲名，兼容带独立子目录的配方。"""
    key = _STRIP_STORE.sub("", path).casefold()
    root = "/lotus/types/recipes/warframerecipes/"
    if not key.startswith(root) or not key.endswith("blueprint"):
        return None
    if lookup and (direct := term(path, "name")).resolved_locale == i18n.current_lang():
        return direct.text
    stem = key[len(root) : -len("blueprint")]
    names = _load("name_zh.json")
    for prefix in (stem, f"{stem}/{stem}"):
        for part, zh, en in (
            ("chassis", "机体", " Chassis"),
            ("helmet", "头部神经光元", " Neuroptics"),
            ("systems", "系统", " Systems"),
        ):
            name = names.get(root + prefix + part + "component", "")
            suffix = en if i18n.is_en() else zh
            if name.endswith(suffix) and (frame := name.removesuffix(suffix).strip()):
                return frame + " " + ui("item.blueprint_suffix").strip()
    return None


def item_name_opt_ex(path: str) -> tuple[Optional[str], bool]:
    """同 :func:`item_name_opt`，另给「是否合成译名（非游戏内原文）」标记。

    调用方（卡面）应在 ``synthetic`` 为真时加注脚说明，别让用户以为是官方文案。
    """
    if not path:
        return (None, False)
    if path.casefold().endswith(_ITEM_BLUEPRINT_MARK.casefold()):
        key = _STRIP_STORE.sub("", path).casefold()
        if key.startswith("/lotus/types/recipes/warframerecipes/"):
            if (direct := term(path, "name")).resolved_locale == i18n.current_lang():
                return direct.text, False
            if name := warframe_blueprint(path, lookup=False):
                return name, True
        if key.startswith("/lotus/language/"):
            resolved = language_term(path)
            return (resolved.text if resolved.resolved_locale else None, False)
        if i18n.is_en():
            if (resolved := term(path, "name")).resolved_locale:
                return (resolved.text, False)
        elif name := official_item_zh(path):
            return (name, False)
        elif (resolved := term(path, "name", "en", official_only=True)).resolved_locale:
            return (resolved.text, False)
        english, _ = language_text(key, exact=True)
        if english and key.startswith("/lotus/types/recipes/"):
            if synth := _blueprint_synth(path):
                return (synth, True)
        if key in (
            "/lotus/types/keys/mummyquestkeyblueprint",
            "/lotus/types/keys/mummyquest/mummyquestkeyblueprint",
        ):
            manual = MANUAL_ITEM_NAMES_EN if i18n.is_en() else MANUAL_ITEM_NAMES
            return (manual[key.rsplit("/", 1)[-1]], False)
        return (english or None, False)
    return (_item_name_raw(path), False)


def official_item_zh(path: str) -> Optional[str]:
    """物品路径 → **官方简中名**（只查官方词表，查不到返回 None，不回落英文 / 美化）。

    两张表、主表优先：``name_zh.json``（DE 官方导出）→ ``name_zh_wfcd.json``
    （WFCD warframe-items 官方 i18n 的补充，只含主表没有的键；新活动资源常先出现在这里，
    如「月华脯」RoadToTauEventResource，2026-10-16 警报实例）。
    """
    if not path:
        return None
    key = path.strip().lower()
    cands = [key]
    # ``/Lotus/StoreItems/Types/...`` 与 ``/Lotus/Types/StoreItems/...`` 两种写法都存在，
    # 而中文词库只收录其中一种。逐个剥掉 ``/StoreItems`` 段（只剥一层 / 全剥）都试一遍，
    # 否则会出现该命中却不命中、退化成英文路径美化的假象。
    if "/storeitems/" in key:
        parts = [p for p in key.split("/") if p]
        for i, seg in enumerate(parts):
            if seg.lower() == "storeitems":
                cands.append("/" + "/".join(parts[:i] + parts[i + 1 :]))
        cands.append(_STRIP_STORE.sub("", key))
    cands = list(dict.fromkeys(cands))
    for tbl in (_load("name_zh.json"), (_load("name_zh_wfcd.json") or {}).get("names") or {}):
        for c in cands:
            if tbl.get(c):
                return tbl[c]
    return None


def _item_name_raw(path: str) -> Optional[str]:
    """官方词库 -> 英文名 -> 路径美化（不含「蓝图」合成）。"""
    if not path:
        return None
    if i18n.is_en() and path.casefold().startswith("/lotus/language/"):
        resolved = language_term(path)
        return resolved.text if resolved.resolved_locale else None
    tail = path.rstrip("/").rsplit("/", 1)[-1]
    m = _CREDIT_PATH.match(tail)
    if cash := _credits_asset(path):
        return cash
    if i18n.is_en():
        resolved = term(path, "name")
        if resolved.resolved_locale == i18n.current_lang():
            return resolved.text
        # 同一组合包可能另有独立的客户端语言键。
        if pack := _prime_pack_name(path):
            return pack
        if resolved.resolved_locale:
            return resolved.text
    else:
        if name := official_item_zh(path):
            return name
        if pack := _prime_pack_name(path):
            return pack
    if m:
        return credits_text(int(m.group(1).replace(",", "")))
    # 内融核心捆包（UncommonFusionBundle 等）变体很多但官方统称「内融核心」
    if tail.lower().endswith("fusionbundle"):
        if i18n.uses_tc_pack():
            return language_term("/Lotus/Language/Game/Marker_FusionBundle").text
        return language_text_zh("/Lotus/Language/Items/FusionBundle") or (
            "Endo" if i18n.is_en() else "内融核心"
        )
    en, _ = language_text(path, exact=i18n.is_en())
    if en:
        m2 = _CREDIT_PATH.match(en)
        if m2:
            return credits_text(int(m2.group(1).replace(",", "")))
        return en
    return None


def item_name(path: str) -> str:
    """DE 资产路径 -> 展示名。多级回退：中文词库 -> 英文名 -> 路径美化。

    worldState 里的路径多是 `/Lotus/StoreItems/...`，而中文词库（name_zh.json，
    取自官方导出）里多为 `/Lotus/Types/...`、`/Lotus/Weapons/...`，
    因此需要剥离 `/StoreItems` 段后重试。
    """
    return item_name_opt(path) or _prettify(path)


# 派系显示名。
#
# ⚠️ 直接用 **DE 官方导出的 Faction 表**（build_de_data.py 由 ExportFactions +
#    官方简中词表重建 factionsData.json），不再手工维护例外表：
#      Grineer / Corpus / Infestation / SENTIENT 官方保留英文；
#      奥罗金 / 合一众 / 低语者 / 炽蛇军 / 科腐者 / 血色面纱 官方有中文译名。
#    （旧实现硬编 FC_MITW -> 墙中人，与官方表的「低语者」不一致；
#      FC_SCALDRA / FC_TECHROT 也因缺少例外表条目而回落成英文。）
# 逐条对照数据与禁用词表见 tests/test_translation_locale.py。
_FACTION_CN: dict[str, str] = {}


def faction_name(code: str) -> str:
    """派系显示名。

    优先取官方简中表（``factionsData.json``）；表里没有的代码再回落到英文原值，
    与游戏内客户端显示一致（不会自己拼中文）。

    Args:
        code: 派系代码（如 ``FC_GRINEER``）或已是英文名（如 ``Grineer``）。

    Returns:
        显示用派系名。
    """
    if code and code.casefold() == "crossfire":
        return (
            "Crossfire"
            if i18n.current_lang() == "en"
            else game_label(
                "/Lotus/Language/Missions/MissionName_Crossfire", "多方交战", "Crossfire"
            )
        )
    if i18n.uses_tc_pack() and code:
        if code.casefold() == "infested":
            code = "FC_INFESTATION"
        if not code.startswith("FC_"):
            key = code.strip().casefold()
            code = _COMMUNITY_FACTION_CODE.get(key, code)
            if not code.startswith("FC_"):
                ids = [
                    name
                    for name, record in (_load_file("factionsData_en.json") or {}).items()
                    if isinstance(record, dict) and record.get("value", "").casefold() == key
                ]
                if len(ids) == 1:
                    code = ids[0]
        return term(f"faction:{code}", "name").display()
    if code in _FACTION_CN:
        return _FACTION_CN[code]
    v = (_load("factionsData.json") or {}).get(code)
    if isinstance(v, dict):
        return _FACTION_CN.get(v.get("value", ""), v.get("value", code))
    return code


_SORTIE_BOSS_KEYS = {
    "HYENA": "BossTheHyena",
    "KELA": "BossKelaDeThaym",
    "VOR": "BossCaptainVor",
    "RUK": "BossGeneralSargasRuk",
    "HEK": "BossCouncilorVayHek",
    "KRIL": "BossLieutenantLechKril",
    "TYL": "BossTylRegor",
    "JACKAL": "BossTheJackal",
    "ALAD": "BossAladV",
    "AMBULAS": "BossAmbulas",
    "NEF": "NefAnyoName",
    "RAPTOR": "BossTheRaptor",
    "PHORID": "BossPhorid",
    "LEPHANTIS": "BossLephantis",
    "INFALAD": "BossInfestedAladV",
}
_SORTIE_MODIFIER_KEYS = {
    "LOW_ENERGY": "EnergyReduction",
    "EXIMUS": "Eximus",
    "HAZARD_RADIATION": "ExtremeRadiation",
    "HAZARD_MAGNETIC": "Magnetic",
    "HAZARD_FOG": "Fog",
    "HAZARD_FIRE": "Fire",
    "HAZARD_ICE": "Ice",
    "HAZARD_COLD": "ExtremeCold",
    "ARMOR": "DoubleArmor",
    "SHIELDS": "DoubleShields",
}


def sortie_boss(code: str) -> str:
    if i18n.uses_tc_pack():
        key = _SORTIE_BOSS_KEYS.get(code.removeprefix("SORTIE_BOSS_"))
        return (
            language_term(f"/Lotus/Language/Bosses/{key}").display() if key else ui("term.missing")
        )
    v = (_load("sortieData.json") or {}).get("bosses", {}).get(code)
    if isinstance(v, dict):
        return v.get("name", code)
    return code


def sortie_modifier(code: str) -> str:
    if i18n.uses_tc_pack():
        if not code:
            return ""
        key = _SORTIE_MODIFIER_KEYS.get(code.removeprefix("SORTIE_MODIFIER_"))
        return (
            language_term(f"/Lotus/Language/Sorties/SOModifier{key}").display()
            if key
            else ui("term.missing")
        )
    return (_load("sortieData.json") or {}).get("modifierTypes", {}).get(code, code)


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------


def _ms(value: Any) -> Optional[int]:
    """{"$date": {"$numberLong": "..."}} / {"$date": ISO 串或数字} / 秒级整数 -> 毫秒时间戳。

    ★ 2026-10-11（B6 健壮性）：Mongo 扩展 JSON 的 ``$date`` 也可能直接是 ISO 字符串
    （``{"$date": "2026-10-11T01:00:00Z"}``）或裸数字；旧实现对字符串调 ``.get`` 抛
    AttributeError ⇒ 整包解析失败。现在三种形态都认，认不出返回 None。
    """
    mongo_ms = False
    if isinstance(value, dict):
        value = value.get("$date")
        if isinstance(value, dict):
            value = value.get("$numberLong")
            mongo_ms = True
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str) and not value.strip().lstrip("-").isdigit():
        try:
            dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        try:
            ms = (dt - datetime(1970, 1, 1, tzinfo=timezone.utc)) // timedelta(milliseconds=1)
            return ms if -62135596800000 <= ms < 253402300800000 else None
        except (ValueError, OSError, OverflowError):
            return None
    try:
        num = value if isinstance(value, float) else int(value)
        if not mongo_ms and abs(num) < 10**11:
            num *= 1000
        ms = int(num)
    except (TypeError, ValueError, OverflowError):
        return None
    return ms if -62135596800000 <= ms < 253402300800000 else None


def _iso(ms: Optional[int]) -> str:
    if ms is None:
        return ""
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat()


def _iso_of(raw: dict, key: str) -> str:
    return _iso(_ms((raw or {}).get(key)))


def _in_window(row: dict, now_ms: int, start_key="Activation", end_key="Expiry") -> bool:
    """仅有一个边界的旧记录按该边界判断。"""
    start, end = _ms(row.get(start_key)), _ms(row.get(end_key))
    return (row.get(start_key) in (None, "") or start is not None and start <= now_ms) and (
        row.get(end_key) in (None, "") or end is not None and now_ms < end
    )


def _current_entry(rows, now_ms: int) -> dict:
    return max(
        (r for r in rows if isinstance(r, dict) and _in_window(r, now_ms)),
        key=lambda r: _ms(r.get("Activation")) or 0,
        default={},
    )


def _oid(raw: Any) -> str:
    if isinstance(raw, dict):
        inner = raw.get("_id") or raw.get("$oid")
        if isinstance(inner, dict):
            inner = inner.get("$oid")
        return str(inner or "")
    return str(raw or "")


# 星球/区域中文名（点位名保留英文，仅汉化括号内的星球）
PLANET_CN = {
    "Earth": "地球",
    "Venus": "金星",
    "Mercury": "水星",
    "Mars": "火星",
    "Phobos": "火卫一",
    "Ceres": "谷神星",
    "Jupiter": "木星",
    "Europa": "欧罗巴",
    "Saturn": "土星",
    "Uranus": "天王星",
    "Neptune": "海王星",
    "Pluto": "冥王星",
    "Sedna": "赛德娜",
    "Eris": "死之阋神星",
    "Deimos": "火卫二",
    "Lua": "月球",
    "Void": "虚空",
    "Veil": "面纱",
    "Kuva Fortress": "赤毒要塞",
    "Zariman": "扎里曼",
    "Duviri": "双衍王境",
    "Fornax": "熔城",
    "FORNAX": "熔城",
    "Perita": "佩里塔",
    "Eris Mortem": "死之阋神星",
    "Ambulas": "安布拉斯",
}


# 区域身份来自 ExportRegions 的区域语言键。Lua 与 Deimos 的同名
# Locations 键分别指 Cervantes 与火卫一的空战节点。
_REGION_LANGUAGE_KEYS = {
    "Mercury": "Locations/Mercury",
    "Venus": "Locations/Venus",
    "Earth": "Locations/Earth",
    "Mars": "Locations/Mars",
    "Phobos": "Locations/Phobos",
    "Ceres": "Locations/Ceres",
    "Jupiter": "Locations/Jupiter",
    "Europa": "Locations/Europa",
    "Saturn": "Locations/Saturn",
    "Uranus": "Locations/Uranus",
    "Neptune": "Locations/Neptune",
    "Pluto": "Locations/Pluto",
    "Sedna": "Locations/Sedna",
    "Eris": "Locations/Eris",
    "Deimos": "InfestedMicroplanet/SolarMapDeimosName",
    "Lua": "Locations/Moon",
    "Void": "Locations/Void",
    "Kuva Fortress": "Locations/Fortress",
    "Zariman": "Zariman/ZarimanRegionName",
    "Duviri": "Locations/Duviri",
    "Höllvania": "1999/1999MapName",
    "Sanctum Anatomica": "Entrati/SolarMapEntratiLabsShortcut",
    "Dark Refractory, Deimos": "TauPrequel/TauPrequelFinal/TauRegion",
    "Fornax": "TauMafia/FornaxTitle",
    "Perita": "TauHighMoon/TauHighMoonName",
    "Eris Mortem": "Locations/Eris",
    "Earth Proxima": "Locations/Earth_SPACE",
    "Venus Proxima": "Locations/Venus_SPACE",
    "Ceres Proxima": None,
    "Jupiter Proxima": "Locations/Jupiter_SPACE",
    "Saturn Proxima": "Locations/Saturn_SPACE",
    "Uranus Proxima": "Locations/Uranus_SPACE",
    "Neptune Proxima": "Locations/Neptune_SPACE",
    "Pluto Proxima": "Locations/Pluto_SPACE",
    "Veil Proxima": "Locations/DeepSpace_SPACE",
    "Derelict": "Locations/Derelict",
    "Conclave": "Locations/Conclave",
    "Dojo": "Locations/Dojo",
    "Sanctuary": "Locations/RelayStationSanctuary",
}
_REGION_ALIASES = {
    "Eris": "Eris Mortem",
    "阋神星": "Eris Mortem",
    "死之阋神星": "Eris Mortem",
    "Veil": "Veil Proxima",
    "Sanctum": "Sanctum Anatomica",
    "FORNAX": "Fornax",
}
_REGION_DISPLAY_ZH = {
    "Höllvania": "霍瓦尼亚",
    "Sanctum": "解剖圣所",
    "Sanctum Anatomica": "解剖圣所",
    "Dark Refractory, Deimos": "深溯池，火卫二",
    "Fornax": "熔城",
    "Perita": "佩里塔",
    "Eris Mortem": "死之阋神星",
    "Derelict": "遗迹船",
    "Conclave": "武形秘仪",
    "Dojo": "道场",
    "Sanctuary": "圣殿",
    **{
        f"{planet} Proxima": f"{name}比邻星域"
        for planet, name in PLANET_CN.items()
        if f"{planet} Proxima" in _REGION_LANGUAGE_KEYS
    },
}


def planet_name(planet_en: str) -> str:
    """通过显式区域身份显示星区，保留既有简中别名。"""
    if planet_en == "Eris":
        planet_en = "Eris Mortem"
    if i18n.uses_tc_pack() and (
        key := _REGION_LANGUAGE_KEYS.get(_REGION_ALIASES.get(planet_en, planet_en))
    ):
        return language_term("/Lotus/Language/" + key, official_en=planet_en).text
    if i18n.is_en():
        return planet_en
    return PLANET_CN.get(planet_en, _REGION_DISPLAY_ZH.get(planet_en, planet_en))


_PLANET_RE = re.compile(r"\(([^)]+)\)\s*$")
_NODE_KEY_RE = re.compile(r"(?:SolNode|EventNode|ClanNode|SettlementNode|HubNode|TauNode)\d+.*")
_TC_NODE_NAME_UNAVAILABLE = "節點名稱暫缺"


def legacy_node_field(node_key: str, field: str) -> tuple[str, str]:
    """由旧节点表读取同键的英文名称或区域。"""
    info = sol_node(node_key)
    value = (info.get("value") or "").strip()
    match = _PLANET_RE.search(value)
    if field == "system":
        return (match[1].strip() if match else "", "solNodes.json")
    if match:
        value = value[: match.start()].strip()
    return ("" if _NODE_KEY_RE.fullmatch(value) else value, "solNodes.json")


def _localized_node_parts(node_key: str) -> tuple[str, str]:
    """为英文及繁中卡面分别提供节点名和星区。"""
    name = term(f"node:{node_key}", "name")
    system = term(f"node:{node_key}", "system").text
    if name.resolved_locale:
        label = (
            planet_name(name.text) if name.source == "solNodes.json" and not system else name.text
        )
    else:
        label = _TC_NODE_NAME_UNAVAILABLE if i18n.uses_tc_pack() else "Node name unavailable"
    return label, system


def _node_name(node_key: str) -> str:
    """分别查节点和星区。当前客户端未收录的历史节点沿用同键英文原名。"""
    if not node_key:
        return ""
    if i18n.is_en():
        label, system = _localized_node_parts(node_key)
        if not system:
            return label
        if i18n.uses_tc_pack():
            return ui("cycles.phase", phase=label, state=system)
        return f"{label} ({system})"
    zh = nodes_zh().get(node_key)
    if zh and zh.get("name"):
        return f"{zh['name']}（{zh['system']}）" if zh.get("system") else zh["name"]
    info = sol_node(node_key)
    name = info.get("value") or node_key
    if _NODE_KEY_RE.fullmatch(name):
        label = "节点名称暂缺"
        if system := legacy_node_field(node_key, "system")[0]:
            return ui("cycles.phase", phase=label, state=planet_name(system))
        return label
    if node_key.endswith("HUB"):
        return name
    if name.strip() in PLANET_CN:
        return PLANET_CN[name.strip()]
    if (m := _PLANET_RE.search(name)) and m[1].strip() in PLANET_CN:
        return name[: m.start()].rstrip() + f"（{PLANET_CN[m[1].strip()]}）"
    return name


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


# ---------------------------------------------------------------------------
# 周期算法（与 wfcd warframe-worldstate-parser 对齐）
# ---------------------------------------------------------------------------


def _fmt_left(ms_left: int) -> str:
    """毫秒差 → 「Xh Ym / Xm Ys / Xs」。

    ★ 2026-09-27（审核 §三）：**负值不再静默钳成 0**。旧写法 ``max(0, …)`` 把
    已过期条目显示成「剩 0s」—— 线上实测 6 条风暴显示 0s，实为 DE 保留下发的
    **上一批已结束**条目（审核拉 worldState 钉死：12 条 = 两批、各 6 条、存活
    90 分钟、相隔 60 分钟，前一批已过期 8 分钟）。负值一律返回「已结束」，
    由调用方决定过滤（`_parse_void_storms` 已过滤）或标注。
    """
    from .formatters import format_countdown

    return format_countdown(ms_left / 1000, "source")


def earth_cycle(cetus: dict) -> dict:
    """地球昼夜 —— 与夜灵平野**共用一个周期**，不是另算的 8 小时循环。

    依据：browse.wf/live 把这两者画在**同一行**（"夜灵平野 / 地球"，挂同一个
    expiry 徽章）；夜灵平野本就位于地球，自转相位天然一致。

    ⚠️ 旧实现自己走 ``(now_s % 28800)`` 的 8 小时循环（4h 白天 / 4h 夜晚），
       于是同一张卡上会同时出现「夜灵平野：白天 剩 1h8m」和
       「地球：夜晚 剩 3h39m」——两条自相矛盾的记录，实测与 browse.wf 对不上。
    """
    if cetus.get("state") not in ("day", "night"):
        return {}
    return {
        "state": cetus["state"],
        "isDay": cetus["state"] == "day",
        "expiry": cetus.get("expiry", ""),
        "timeLeft": cetus.get("timeLeft", ""),
    }


# 夜灵平野 / 赏金周期：150 分钟（100 分钟白天 + 50 分钟夜晚）
CETUS_PERIOD_S = 9000
CETUS_NIGHT_MS = 50 * 60_000


def cetus_cycle(bounty_end_ms: Optional[int], now_ms: int) -> dict:
    """夜灵平野：希图斯赏金截止 = 当前期相结束；剩 >50 分钟为白天。

    与 browse.wf 的 ``cycleNightStart = bountyExpiry - 50min`` 一致。
    ⚠️ 不要对 expiry 做「截断到分钟」：DE 下发的是毫秒级（如 ``...:44.656``），
       截断会平白引入最多 59 秒误差，卡面倒计时与游戏内 / browse.wf 就对不上。
    """
    if bounty_end_ms is None:
        return {}
    period = CETUS_PERIOD_S * 1000
    remaining = (bounty_end_ms - now_ms) % period or period
    day = remaining > CETUS_NIGHT_MS
    left = remaining - CETUS_NIGHT_MS if day else remaining
    return {
        "state": "day" if day else "night",
        "isDay": day,
        "expiry": _iso(now_ms + left),
        "timeLeft": _fmt_left(left),
    }


def vallis_cycle(now_ms: int) -> dict:
    loop, cold = 1600, 1200  # 26min40s 循环：冷 20min / 暖 6min40s
    epoch = int(datetime(2026, 2, 4, 19, 46, 48, tzinfo=timezone.utc).timestamp() * 1000)
    since = (now_ms - epoch) % (loop * 1000)
    to_full = loop * 1000 - since
    warm = to_full > cold * 1000  # 暖期在循环尾段
    left = to_full - cold * 1000 if warm else to_full
    return {
        "state": "warm" if warm else "cold",
        "isWarm": warm,
        "expiry": _iso(now_ms + left),
        "timeLeft": _fmt_left(left),
    }


# 双衍王境情绪（螺旋）：官方简中译名取自 oracle 补充词表
#   /Lotus/Language/Duviri/{Sad,Scared,Happy,Angry,Jealous}MoodTitleShort
# 顺序与 DE 的 5 值循环一致（悲伤→恐惧→喜悦→愤怒→嫉妒），每相 2 小时。
DUVIRI_STATES = ["Sorrow", "Fear", "Joy", "Anger", "Envy"]
DUVIRI_STATES_CN = {
    "Sorrow": "悲伤",
    "Fear": "恐惧",
    "Joy": "喜悦",
    "Anger": "愤怒",
    "Envy": "嫉妒",
}


def duviri_mood_cn(mood: str) -> str:
    """Sorrow -> 悲伤（未知值原样返回）。"""
    if i18n.is_en():
        return mood
    return DUVIRI_STATES_CN.get(mood, mood)


# 1999 日历「增益覆写」条目名 —— **兜底表**（主路径查官方键）。
#
# 旧注释「DE 的简中导出里没有这一批字符串」是**错的**：`/Lotus/Language/1999/`
# 官方有 **716** 键，每条覆写都有 `<尾段>Name`（如
# `/Lotus/Language/1999/MeleeCritChanceName` = 熟能生巧）。以前落英文是因为本地
# 36k 表没收录这个命名空间，不是因为 DE 没给。
#
# 现在主路径 = `/Lotus/Upgrades/Calendar/<尾段>` -> `/Lotus/Language/1999/<尾段>Name`
# -> `<尾段>`（归一化、大小写/分隔符不敏感）；本表降级为**兜底**，
# 且**表内每条都必须与官方值逐字一致**（测试复算）。
#
# ★ 2026-09-27 按官方值订正 **15** 条（原手编与官方不符）：
#   Armor 皮糙肉厚→硬化装甲 ｜ AttackAndMovementSpeedOnCritMelee 一触即散→快刀斩乱麻
#   BlastEveryXShots 爆破狂欢→爆炸派对 ｜ CompanionDamage 坚实后盾→好兄弟
#   CompanionsRadiationChance 友方辐射→辐射支援 ｜ EnergyRestoration 浓缩能量→特浓咖啡
#   EnergyWavesOnCombo 连击冲击波→波动连段 ｜ FinisherChancePerComboMultiplier 连击杀手→杀意连段
#   GasChanceToPrimaryAndSecondary 剧毒射击→毒气弹头 ｜ MagnetStatusPull 引力牵引→吸引力
#   MagnitizeWithinRangeEveryXCasts 磁力威胁→磁场威胁 ｜ OvershieldCap 硬化护盾→硬质化
#   PowerStrengthAndEfficiencyPerEnergySpent 力量压制→能量过载 ｜ PunchToPrimary 穿孔卡→打孔纸带
#   RadiationProcOnTakeDamage 心灵反馈→精神反击
#
# ★ 2026-09-28 §四：**本轮起官方查表已覆盖现行覆写池全部 38 条**（可由
#   `_calendar_upgrade_zh()` 逐条复算，0 未解出）⇒ 本表**仅作离线/查表失败兜底**，
#   新增条目**一律先与官方对拍**再写进来。38 条全表见审核产物
#   `1999取证-20260928/1999覆写池-38条-code与官方简中.md`。
CAL_UPGRADE_CN = {
    "/Lotus/Upgrades/Calendar/MeleeCritChance": "熟能生巧",
    "/Lotus/Upgrades/Calendar/EnergyOrbToAbilityRange": "极限拓展",
    "/Lotus/Upgrades/Calendar/HealingEffects": "应急特效药",
    "/Lotus/Upgrades/Calendar/OrbsDuplicateOnPickup": "靶向治疗",
    "/Lotus/Upgrades/Calendar/RefundBulletOnStatusProc": "随意开火",
    "/Lotus/Upgrades/Calendar/SharedFreeAbilityEveryXCasts": "有福同享",
    "/Lotus/Upgrades/Calendar/MeleeAttackSpeed": "毫不留情",
    "/Lotus/Upgrades/Calendar/AbilityStrength": "力量飙升",
    "/Lotus/Upgrades/Calendar/MagazineCapacity": "重型弹匣",
    "/Lotus/Upgrades/Calendar/ElectricStatusDamageAndChance": "瓶装闪电",
    "/Lotus/Upgrades/Calendar/CompanionsBuffNearbyPlayer": "人多势众",
    "/Lotus/Upgrades/Calendar/GenerateOmniOrbsOnWeakKill": "强制输血",
    "/Lotus/Upgrades/Calendar/Armor": "硬化装甲",
    "/Lotus/Upgrades/Calendar/AttackAndMovementSpeedOnCritMelee": "快刀斩乱麻",
    "/Lotus/Upgrades/Calendar/BlastEveryXShots": "爆炸派对",
    "/Lotus/Upgrades/Calendar/CompanionDamage": "好兄弟",
    "/Lotus/Upgrades/Calendar/CompanionsRadiationChance": "辐射支援",
    "/Lotus/Upgrades/Calendar/EnergyRestoration": "特浓咖啡",
    "/Lotus/Upgrades/Calendar/EnergyWavesOnCombo": "波动连段",
    "/Lotus/Upgrades/Calendar/FinisherChancePerComboMultiplier": "杀意连段",
    "/Lotus/Upgrades/Calendar/GasChanceToPrimaryAndSecondary": "毒气弹头",
    "/Lotus/Upgrades/Calendar/MagnetStatusPull": "吸引力",
    "/Lotus/Upgrades/Calendar/MagnitizeWithinRangeEveryXCasts": "磁场威胁",
    "/Lotus/Upgrades/Calendar/OvershieldCap": "硬质化",
    "/Lotus/Upgrades/Calendar/PowerStrengthAndEfficiencyPerEnergySpent": "能量过载",
    "/Lotus/Upgrades/Calendar/PunchToPrimary": "打孔纸带",
    "/Lotus/Upgrades/Calendar/RadiationProcOnTakeDamage": "精神反击",
    # —— 手编表原先漏掉的 4 条（本期线上/常见轮换里出过，官方键都在）——
    "/Lotus/Upgrades/Calendar/RadialJavelinOnHeavy": "重型标枪",
    "/Lotus/Upgrades/Calendar/ElectricalDamageOnBulletJump": "电能飞跃",
    "/Lotus/Upgrades/Calendar/MeleeSlideFowardMomentumOnEnemyHit": "斩筋断骨",
    "/Lotus/Upgrades/Calendar/StatusChancePerAmmoSpent": "累积弹匣",
}


def duviri_cycle(now_ms: int) -> dict:
    """双衍王境螺旋（情绪）周期。

    与 browse.wf 的算法一致：``idx = floor(now_ms / 2h) % 5``（无需额外锚点偏移）。
    旧实现用 ``(now_s - 52) % 36000 // 7200``，在每小时的头 52 秒内会错相，
    且状态名直接输出英文（Fear 等），与游戏内「恐惧」不一致。

    Returns:
        ``{"state", "spiral", "stateCn", "choices", "expiry", "timeLeft"}``；
        ``choices`` 为当前及后续共 3 相（与 warframestat 的 duviriCycle.choices 对齐）。
    """
    period = 7200 * 1000  # 2 小时
    idx = (now_ms // period) % len(DUVIRI_STATES)
    left = period - (now_ms % period)
    state = DUVIRI_STATES[idx]
    choices = [DUVIRI_STATES[(idx + i) % 5] for i in range(3)]
    # spiral 字段只存英文状态名，中文名由 stateCn 提供；
    # 后缀由 fmt_cetus 统一加，避免「Sorrow Spiral 螺旋」重复拼。
    return {
        "state": state,
        "spiral": state,
        "stateCn": duviri_mood_cn(state),
        "choices": choices,
        "choicesCn": [duviri_mood_cn(c) for c in choices],
        "expiry": _iso(now_ms + left),
        "timeLeft": _fmt_left(left),
        "leftMs": left,
    }


# 扎里曼号派系轮换（Grineer / Corpus）。
#   · 节拍 = 赏金周期 150 分钟 —— 实测 `ZarimanSyndicate.Expiry` 与
#     `CetusSyndicate.Expiry` **逐毫秒相同**（如 2026-09-12 06:19:44.656Z），
#     browse.wf 也是拿同一个 `bounty-cycle.expiry` 画它的倒计时。
#   · 派系没有独立字段，而是由 **`Seed` 的最低位**决定。这是 browse.wf oracle
#     的做法（`wf.browse.oracle/bounty-cycle.pluto`，取自游戏脚本
#     `SyndicateMissionGenerator.lua` 的 CheckFaction 判据）：
#         zarimanFaction = {"FC_GRINEER","FC_CORPUS"}[(Seed & 1) + 1]
#     实测校验：当前周期 Seed=34370（偶）-> oracle 报 FC_GRINEER ✔
#              2026-09-09 抓包 Seed=59621（奇）-> FC_CORPUS ✔
#   · ⚠️ 不要拿 CetusSyndicate 的 Seed 来算：同一周期内它可能与 Zariman 的**不同**
#     （实测 59620 vs 59621），用错会把派系整体反掉。
#   · ⚠️ 也不要改成「周期序号奇偶」的推算 —— Seed 由 DE 每周期直接下发，
#     自校准、永不漂移；推算版本一旦遇到维护/版本更新重置周期链就会错。
_ZARIMAN_STATES = ("grineer", "corpus")


def zariman_cycle(seed: Optional[int], expiry_ms: Optional[int], now_ms: int) -> dict:
    """扎里曼号：Grineer / Corpus 派系轮换（周期同赏金，150 分钟一换）。

    Args:
        seed: ``ZarimanSyndicate.Seed``，最低位 0 = Grineer / 1 = Corpus。
        expiry_ms: 该周期的结束时间戳（毫秒）。
        now_ms: 当前时间戳（毫秒）。
    """
    if not expiry_ms:
        return {}
    left = max(0, expiry_ms - now_ms)
    if seed is None:
        # ★ 2026-10-11：没有 Seed 就判不出派系 —— 返回「未知」，不再默认成 grineer
        #   （旧写法 ``int(seed or 0)`` 把缺字段当偶数，卡面上是一条编出来的派系）。
        return {
            "state": "unknown",
            "stateCn": "未知",
            "expiry": _iso(expiry_ms),
            "timeLeft": _fmt_left(left),
        }
    state = _ZARIMAN_STATES[(int(seed) & 1)]
    return {
        "state": state,
        "stateCn": "Grineer" if state == "grineer" else "Corpus",
        "expiry": _iso(expiry_ms),
        "timeLeft": _fmt_left(left),
    }


# ---------------------------------------------------------------------------
# 各结构解析
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def _synth_table() -> list[dict]:
    # 静态表（随包分发），worldstate 每 30 s 解析一次都会用到 ⇒ 只读一次盘
    import json as _json
    from pathlib import Path as _P

    try:
        return _json.loads(
            (_P(__file__).parent / "data" / "synth_targets.json").read_text(encoding="utf-8")
        )
    except Exception:  # noqa: BLE001
        return {}


def _parse_synth(raw: dict) -> list[dict]:
    """结合仪式目标（DE 源无此项，用 WFCD 静态表带出）。

    静态表的 mission/planet/faction 都是英文，这里补齐官方中文：
    节点名取 ``nodes_zh.json``（DE 官方导出），星球与派系走各自的中文表。
    """
    table = _synth_table()
    out = []
    for en, locs in table.items():
        first = (locs or [{}])[0]
        mission_en = first.get("mission", "")
        planet_en = first.get("planet", "")
        key = node_key_of(mission_en, planet_en)
        out.append(
            {
                "name": en,
                "planet": planet_name(planet_en),
                "mission": mission_en,
                "node": _node_name(key) if key else mission_en,
                "type": first.get("type", ""),
                "faction_en": first.get("faction", ""),
                "faction": faction_name(first.get("faction", "")),
                "spawn": first.get("spawn", ""),
                "active": True,
            }
        )
    return out


@lru_cache(maxsize=1)
def _fissure_mission_names() -> dict[str, tuple[str, str]]:
    """索引官方任务代码、稳定名称和社区兼容名称。"""
    en_types = _load("mission_types_en.json") or {}
    zh_types = _load_file("mission_types_zh.json") or {}
    legacy = _load("missionTypes.json") or {}
    names = {}
    for code in dict.fromkeys((*en_types, *legacy)):
        old = legacy.get(code, {}).get("value", "")
        en = en_types.get(code) or old or code
        zh = zh_types.get(code) or en
        for alias in (code, en, zh, old):
            if alias:
                names.setdefault(alias.casefold(), (zh, en))
    zh_nodes = _load_file("nodes_zh.json") or {}
    for key, node in (_load("nodes_en.json") or {}).items():
        if en := node.get("type"):
            zh = (zh_nodes.get(key) or {}).get("type") or en
            names.setdefault(en.casefold(), (zh, en))
            names.setdefault(zh.casefold(), (zh, en))
    for alias, canonical in {
        "遭遇战": "skirmish",
        "assassinate": "assassination",
        "营救": "rescue",
        "感染打捞": "infested salvage",
        "炼金": "alchemy",
        "虚空级联": "void cascade",
    }.items():
        if canonical in names:
            names.setdefault(alias, names[canonical])
    return names


def _humanize_unknown_mission(raw: str) -> str:
    """将未知 MT_* 或带下划线的社区任务模式规整为可读英文（如 Convoy_defense -> Convoy Defense）。"""
    text = (raw or "").strip()
    if not text:
        return ""
    if text.startswith("MT_"):
        text = text[3:]
    elif "_" not in text:
        return text
    words = [w for w in text.replace("_", " ").split() if w]
    return " ".join(w if w.isupper() and len(w) <= 3 else w.capitalize() for w in words)


def fissure_mission(node: str, *reported: str) -> tuple[str, str]:
    """返回当前语言任务名与稳定英文键，只有缺值或泛称时才补节点模式。"""
    names = _fissure_mission_names()
    for value in reported:
        value = value.strip() if isinstance(value, str) else ""
        if value and value.casefold() not in {"mt_railjack", "railjack"}:
            match = names.get(value.casefold())
            if match is None and ("_" in value and not value.startswith("MT_")):
                match = names.get(value.replace("_", " ").casefold())
            zh, en = match or (value, value)
            if i18n.uses_tc_pack():
                official_en = en if match else sol_node(node).get("type") or ""
                if official_en.casefold() != en.casefold():
                    official_en = ""
                return _fissure_mission_tc(value, en, official_en=official_en), en
            localized = (
                term(value, "name").text if i18n.locale_view() and value.startswith("MT_") else ""
            )
            if match is None and not localized:
                pretty = _humanize_unknown_mission(value)
                return pretty, pretty
            return localized or (en if i18n.is_en() else zh), en
    en = ((_load("nodes_en.json") or {}).get(node) or {}).get("type") or sol_node(node).get(
        "type", ""
    )
    zh, en = names.get(en.casefold(), (en, en))
    if i18n.uses_tc_pack():
        return _fissure_mission_tc("", en, official_en=en), en
    return (en if i18n.is_en() else zh), en


def _fissure_mission_tc(reported: str, canonical: str, *, official_en: str) -> str:
    if not canonical:
        return ""
    direct = {
        "skirmish": "/Lotus/Language/Missions/MissionName_Railjack",
        "volatile": "/Lotus/Language/Missions/MissionName_RailjackVolatile",
        "mirror defense": "/Lotus/Language/Missions/MissionName_DualDefense",
        "conjunction survival": "/Lotus/Language/Missions/MissionName_VoidEclipse",
        "salvage": "/Lotus/Language/Missions/MissionName_Purify",
        "infested salvage": "/Lotus/Language/Missions/MissionName_Purify",
    }
    if key := direct.get(canonical.casefold()):
        return language_term(key, official_en=official_en).display()
    code = reported if reported.startswith("MT_") else _export_mission_code(canonical.casefold())
    english = "" if official_en.startswith("MT_") else official_en
    return term(f"mission:{code or canonical}", "name", official_en=english).display()


@lru_cache(maxsize=256)
def _export_mission_code(english: str) -> str:
    matches = [
        code
        for code, value in (_load_file("mission_types_en.json") or {}).items()
        if value.casefold() == english
    ]
    return matches[0] if len(matches) == 1 else ""


def _parse_fissures(raw: dict) -> list[dict]:
    out = []
    for src, is_storm in (("ActiveMissions", False), ("VoidStorms", True)):
        for m in raw.get(src) or []:
            tier, tier_num = fissure_tier(m.get("Modifier") or m.get("ActiveMissionTier") or "")
            node = m.get("Node") or ""
            code = m.get("MissionType") or ""
            mission, mission_key = fissure_mission(node, code)
            out.append(
                {
                    "id": _oid(m.get("_id")),
                    "node": _node_name(node),
                    "nodeKey": node,
                    "missionType": mission,
                    "missionKey": mission_key,
                    "missionCode": code,
                    "tier": tier,
                    "tierNum": tier_num,
                    "isHard": bool(m.get("Hard")),
                    "isStorm": is_storm,
                    "activation": _iso_of(m, "Activation"),
                    "expiry": _iso_of(m, "Expiry"),
                    "enemy": sol_node(m.get("Node", "")).get("enemy", ""),
                }
            )
    return out


def node_level(key: str) -> str:
    """节点敌人等级区间，如 ``33-35级``；无数据返回空串。"""
    lv = (nodes_zh().get(key) or {}).get("level")
    if lv:
        return level_text(lv)
    return ""


def level_text(lv: str) -> str:
    """敌人等级区间：``33-35级`` / ``Lv 33-35``。"""
    return ui("common.level", level=lv)


# 执刑官猎杀三个阶段的敌人等级 —— **wiki `Archon Hunt` 原文**（Rules 节）：
#   "Enemy level is based on the mission: First Mission: Level 130-135 /
#    Second Mission: Level 135-140 / Third Mission: Level 145-150"
# 与节点本身的星图等级**无关**（旧实现套用普通节点等级，卡面成了「15-17级」）。
# wiki 未给钢铁之路下的等级 ⇒ 不写（不推算、不编）。
ARCHON_STAGE_LEVELS = ("130-135级", "135-140级", "145-150级")
_ARCHON_STAGE_RANGES = ("130-135", "135-140", "145-150")


def archon_stage_level(index: int) -> str:
    """执刑官第 index 阶段（0 起）的敌人等级文本，按当前显示语言。"""
    if 0 <= index < len(_ARCHON_STAGE_RANGES):
        return level_text(_ARCHON_STAGE_RANGES[index])
    return ""


def archon_code(boss_code: str) -> str:
    """``SORTIE_BOSS_NIRA`` -> ``Nira``（非执刑官返回空串）。"""
    code = (boss_code or "").upper()
    for name in ("AMAR", "NIRA", "BOREAL"):
        if code.endswith(name):
            return name.capitalize()
    return ""


def archon_name(boss_code: str) -> str:
    """执刑官官方简中名：``/Lotus/Language/Narmer/Archon<X>``（如 执刑官混沌蛇主）。

    官方词表查不到时回落 sortieData 的英文名（``Archon Nira``），不拼中英混写。
    """
    code = archon_code(boss_code)
    if code:
        zh = language_text_zh(f"/Lotus/Language/Narmer/Archon{code}")
        if zh:
            return zh
    return sortie_boss(boss_code)


def _parse_sortie(entry: dict, *, archon: bool) -> dict:
    variants_src = entry.get("Variants") or entry.get("Missions") or []
    variants = [
        {
            "node": _node_name(v.get("node", "")),
            "nodeKey": v.get("node", ""),
            "level": (archon_stage_level(i) if archon else node_level(v.get("node", ""))),
            "missionType": mission_type(v.get("missionType", "")),
            "modifier": sortie_modifier(v.get("modifierType", "")),
        }
        for i, v in enumerate(variants_src)
    ]
    boss_code = entry.get("Boss", "")
    return {
        "id": _oid(entry.get("_id")),
        # ★ 2026-10-11：执刑官名走官方词表（执刑官混沌蛇主 / 欺谋狼主 / 诡文枭主），
        #   不再拼「执刑官 Archon Nira」；bossCode 供卡面按代码匹配源力石颜色。
        "boss": archon_name(boss_code) if archon else sortie_boss(boss_code),
        "bossCode": archon_code(boss_code) if archon else "",
        "variants": variants,
        "activation": _iso_of(entry, "Activation"),
        "expiry": _iso_of(entry, "Expiry"),
    }


def _parse_void_trader(entry: dict, now_ms: int) -> dict:
    act, exp = _ms(entry.get("Activation")), _ms(entry.get("Expiry"))
    if act is None or exp is None or act >= exp:
        return {}
    active = act <= now_ms < exp
    inventory = []
    for it in entry.get("Manifest") or []:
        # 商品名要走 item_name()（含官方简中物品表），只用 language_text() 会
        # 整列落成英文。
        #
        # ★★ 字段名以 **DE 官方 worldState.php 实测**为准（2026-09-18）：
        #    ``ItemType / PrimePrice / RegularPrice``。原来按 warframestat.us
        #    的字段名（StoreItem / ItemPrice / CreditPrice）读 —— DE 源里根本
        #    没有这些键，整卡落成「? 杜卡德 ? 现金」。这里保留旧键做兜底，
        #    万一哪天切回 warframestat 源也不至于再坏一次。
        # ★ 2026-10-16：路径原样留档，供当期货单按**商品类别**分组排版
        #   （core/baro.py::group_of_store 判定，render 的行首彩色芯片）。
        #   之前这里读完就丢，货单只能按 DE 的原始混杂顺序两列排（玩家反馈
        #   「同种类的商品放一块」就没数据基础）。缺键时留空串 = 归「其他」。
        store = it.get("ItemType") or it.get("StoreItem", "")
        inventory.append(
            {
                "item": item_name(store),
                "ducats": it.get("PrimePrice", it.get("ItemPrice", "?")),
                "credits": it.get("RegularPrice", it.get("CreditPrice", "?")),
                "store": store,
            }
        )
    character = entry.get("Character") or ""
    if "Baro" in character or "Teel" in character:
        # DE 源给的是「Baro'Ki Teel」（官方拼写彩蛋），统一成常用名
        character = "Baro Ki'Teer"
    if i18n.uses_tc_pack():
        character = language_term("/Lotus/Language/G1Quests/VoidTraderName").text
    return {
        "id": _oid(entry.get("_id")),
        "character": character,
        "location": _node_name(entry.get("Node", "")),
        "activation": _iso(act),
        "expiry": _iso(exp),
        "active": active,
        "inventory": inventory,
    }


def _parse_daily_deals(raw: dict) -> list[dict]:
    out = []
    for d in raw.get("DailyDeals") or []:
        # ★ 用 item_name() 而不是 language_text()。
        #   language_text() 只查**英文**表（languages.json），而不少商店商品
        #   （聚焦晶体、增幅器等）的官方简中在**物品名表** name_zh.json 里，
        #   两者 key 段也不同（`/StoreItems/Upgrades/...` vs `/upgrades/...`）。
        #   维护者 2026-09-17 反馈的「Greater Zenurik Lens 没汉化」就是
        #   这条路径只走英文表导致的 —— item_name() 会按
        #   中文词库 → 英文名 → 路径美化 逐级回退，并自动剥离 /StoreItems。
        out.append(
            {
                "item": item_name(d.get("StoreItem", "")),
                "originalPrice": d.get("OriginalPrice"),
                "salePrice": d.get("SalePrice"),
                "discount": d.get("Discount"),
                "total": d.get("AmountTotal"),
                "sold": d.get("AmountSold"),
                "expiry": _iso_of(d, "Expiry"),
            }
        )
    return out


def _event_identity(source, asset_id="", language_key="", parameters=None):
    return {
        "asset_id": asset_id,
        "language_key": language_key,
        "parameters": dict(parameters or {}),
        "source": source,
    }


def _script_parameters(row):
    raw = row.get("parameters") or row.get("params") or {}
    if isinstance(raw, dict):
        return dict(raw)
    if not isinstance(raw, (list, tuple)):
        return {}
    return {
        entry["n"]: entry["v"]
        for entry in raw
        if isinstance(entry, dict) and "n" in entry and "v" in entry
    }


def _bind_script_text(text, parameters):
    for slot, value in parameters.items():
        text = text.replace(f"|{slot}|", str(value))
    return text


def _nightwave_metadata():
    return (_load_file("nightwave_zh.json") or {}).get("challenges") or {}


def _nightwave_keys(path):
    base = f"/Lotus/Language/NightwaveChallenges/Challenge_{path.rsplit('/', 1)[-1]}"
    return base + "_Name", base + "_Description"


def nightwave_text(path: str) -> tuple[str, str]:
    """活动资产键对应的英文标题和描述模板。"""
    english = _load_file("languages_en.json") or {}
    name, description = _nightwave_keys(path)
    return english.get(name) or "", english.get(description) or ""


def _nightwave_challenge(path, source, row):
    meta = _nightwave_metadata().get(path) or {}
    title_key, desc_key = _nightwave_keys(path) if path else ("", "")
    params = _script_parameters(row)
    count = row.get("required", meta.get("required"))
    if count is not None:
        params.setdefault("COUNT", count)
    title = desc = ""
    title_source = desc_source = "client"
    if path and i18n.uses_tc_pack():
        name_result = language_term(title_key)
        desc_result = term(desc_key, "text", parameters=params)
        title = name_result.text if name_result.resolved_locale else ""
        desc = desc_result.text if desc_result.resolved_locale else ""
    elif path and i18n.is_en():
        title, desc = nightwave_text(path)
    elif path:
        title, desc = meta.get("name") or "", meta.get("desc") or ""
    if not title:
        title = row.get("title") or language_text(path)[0] or _prettify(path)
        title_source = source if row.get("title") else "asset"
    if not desc:
        desc = row.get("desc") or row.get("description") or ""
        desc_source = source if desc else ""
    if i18n.current_lang() != "zh":
        desc = _bind_script_text(desc, params)
    return {
        "id": _oid(row.get("id") or row.get("_id")),
        "title": re.sub(r"^Season (Daily|Weekly) (Permanent )?", "", title),
        "desc": desc,
        "standing": row.get("standing") or row.get("reputation") or meta.get("standing"),
        "required": params.get("COUNT"),
        "path": path,
        "isDaily": bool(
            row.get("isDaily") or row.get("Daily") or row.get("IsDaily") or "/Daily/" in path
        ),
        "isElite": bool(
            row.get("isElite")
            or row.get("Elite")
            or row.get("IsElite")
            or "Elite" in title
            or "/WeeklyHard/" in path
        ),
        "activation": row.get("activation") or _iso_of(row, "Activation"),
        "expiry": row.get("expiry") or _iso_of(row, "Expiry"),
        "title_source": title_source,
        "desc_source": desc_source,
        "description_key": desc_key,
        **_event_identity(source, path, title_key, params),
    }


def _parse_nightwave(season: dict) -> dict:
    return {
        "id": _oid(season.get("_id")),
        "season": season.get("Season"),
        "phase": season.get("Phase"),
        "activation": _iso_of(season, "Activation"),
        "expiry": _iso_of(season, "Expiry"),
        "activeChallenges": [
            _nightwave_challenge(ch.get("Challenge") or "", "de", ch)
            for ch in season.get("ActiveChallenges") or []
        ],
    }


def community_nightwave(value):
    by_tail = {}
    for path in _nightwave_metadata():
        by_tail.setdefault(path.rsplit("/", 1)[-1].casefold(), []).append(path)
    rows = []
    for row in value.get("activeChallenges") or []:
        path = row.get("asset_id") or row.get("path") or row.get("uniqueName") or ""
        if not path:
            tail = re.sub(r"^\d+", "", str(row.get("id") or "")).casefold()
            matches = by_tail.get(tail) or []
            path = matches[0] if len(matches) == 1 else ""
        rows.append(_nightwave_challenge(path, "community", row))
    return dict(value, activeChallenges=rows, source="community")


# 2026-11-09 快照中按警报 ID 对拍 DE 的 descText 与社区接口的英文 description。
_ALERT_TITLES_EN = {
    "/Lotus/Language/Alerts/TennoUnitedAlert": "Tenno United Alert",
    "/Lotus/Language/Alerts/LotusGiftDesc": "Gift From The Lotus",
    "/Lotus/Language/TauPrologue/EventAlertTitle": "Moonflesh Locus Detected",
}
_ALERT_KEYS_BY_TITLE = {text.casefold(): key for key, text in _ALERT_TITLES_EN.items()}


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


def _credits_asset(path, *, alert=False):
    if "/types/pickups/credits/" in path.casefold():
        if match := _CREDIT_PATH.fullmatch(path.rstrip("/").rsplit("/", 1)[-1]):
            amount = int(match[1].replace(",", ""))
            if alert:
                from .formatters import format_currency

                return format_currency("credits", amount, "alert")
            return credits_text(amount)
    return ""


def _reward_facts(reward):
    reward = reward if isinstance(reward, dict) else {}
    pairs = []
    known = set()
    for item in reward.get("countedItems") or []:
        if isinstance(item, dict) and (path := item.get("ItemType")):
            count = item.get("ItemCount")
            pairs.append((path, int(count) if isinstance(count, (int, float)) and count > 0 else 1))
            known.add(path)
    for item in reward.get("items") or []:
        path = item.get("ItemType") if isinstance(item, dict) else item
        count = item.get("ItemCount") if isinstance(item, dict) else 1
        if isinstance(path, str) and path and path not in known:
            pairs.append((path, int(count) if isinstance(count, (int, float)) and count > 0 else 1))
    return {
        "credits": reward.get("credits"),
        "items": [p for p, _ in pairs],
        "counts": [c for _, c in pairs],
    }


def _alert_title(key: str, parameters=None) -> str:
    if i18n.uses_tc_pack() and key:
        return _tc_event_text(key, "", parameters)[0] or _ALERT_TITLES_EN.get(key, "")
    text = language_text_zh(key)
    if text or not i18n.is_en():
        return text
    en = language_text(key)[0]
    if en and not _is_placeholder(en):
        return _clean_lang_text(en)
    return _ALERT_TITLES_EN.get(key, "")


def tc_alert_rewards(reward: dict) -> list[str]:
    """按警报奖励路径取官方显示名，数量来自同一条奖励记录。"""
    names = []
    counts = reward.get("counts") or []
    for index, path in enumerate(reward.get("items") or []):
        result = term(path, "name")
        name = (
            _credits_asset(path, alert=True)
            or warframe_blueprint(path)
            or (result.text if result.resolved_locale else _prettify(path))
        )
        count = counts[index] if index < len(counts) else 1
        names.append(f"{name} ×{count}" if count > 1 else name)
    return names


def _parse_alerts(raw: dict) -> list[dict]:
    """警报解析（★ C3 2026-10-03 重写）。

    DE 官方字段是 **MissionInfo**（旧实现读 "Mission" ⇒ 全空 ⇒ 卡面「奖励：?」，
    线上实证：3 条 LotusGift 活动型警报的 loc/type/faction/奖励全丢）。本函数
    兼容两源形态（DE MissionInfo / 社区 Mission）并富化：
    location→中文节点、missionType→中文类型、faction→中文派系、等级区间、
    missionReward.credits、items（保留**路径**，由客户端经 WM gameRef 索引解析
    中文名，见 api_client._resolve_alert_items）、descText→当前语言标题。
    """
    out = []
    for a in raw.get("Alerts") or []:
        mission = a.get("MissionInfo") or a.get("Mission") or {}
        reward = mission.get("missionReward") or mission.get("Reward") or {}
        reward = _reward_facts(reward)
        paths = reward["items"]
        source = raw.get("source", "de")
        key = mission.get("descText") or ""
        params = _script_parameters(mission) or _script_parameters(a)
        title = _bind_script_text(_alert_title(key, params), params)
        title_source = "client" if title else ""
        if not title and (original := mission.get("description")):
            localized = _community_text(original)
            if i18n.is_en() or i18n.uses_tc_pack() or localized != original:
                title = localized
                title_source = source
        out.append(
            {
                "id": _oid(a.get("_id")),
                "active": True,
                "activation": _iso_of(a, "Activation"),
                "expiry": _iso_of(a, "Expiry"),
                "tag": a.get("Tag") or "",
                "mission": {
                    "node": _node_name(mission.get("location") or mission.get("node", "")),
                    "type": mission_type(mission.get("missionType") or mission.get("type", "")),
                    "faction": faction_name(mission.get("faction", "")),
                    "min_level": mission.get("minEnemyLevel"),
                    "max_level": mission.get("maxEnemyLevel"),
                    "desc": title,
                    "title_source": title_source,
                    "reward": dict(reward, item=_prettify(paths[0]) if paths else None),
                },
                **_event_identity(source, mission.get("asset_id") or key, key, params),
            }
        )
    return out


def _parse_invasions(raw: dict, now_ms: Optional[int] = None) -> list[dict]:
    """入侵：按「双方占比」解析。

    DE 的 ``Count`` 是**攻击方**的净推进点数，可为负（被反推）。游戏内的两条进度条
    显示的其实是双方占比：``攻击方 = (Goal + Count) / (2·Goal)``、防御方为其补数。
    旧实现只输出 ``Count/Goal``（负数直接夹成 0%），把「48% vs 52%」显示成
    「攻击方 0%（被反推 4%）」，与游戏内完全对不上。

    ★ 2026-10-11 **Infested 入侵口径不同**：玩家只能协助防御方，``Count`` 从 0
    单向走到 ``-Goal``（实测已完成条目 Count=-41368 / Goal=41000）⇒ 攻击方
    （Infested）起点 100%、防御方起点 0%，``攻击方 = (1 + Count/Goal) × 100``。
    依据：WFCD warframe-worldstate-parser ``lib/models/Invasion.ts``
    （``completion = (1 + Count/Goal) * (vsInfestation ? 100 : 50)``，
    「Grineer vs. Corpus invasions start at 50, Infested invasions start at 100」）；
    判据同该实现：``DefenderMissionInfo.faction`` 含 infest（兼认攻方 ``Faction``）。
    旧口径对 Infested 一律按 50 起算，把「21% vs 79%」显示成「11% vs 89%」。
    """
    out = []
    for inv in raw.get("Invasions") or []:
        if not isinstance(inv, dict):
            raise ValueError("入侵条目格式错误")
        if inv.get("Completed") or (now_ms is not None and not _in_window(inv, now_ms)):
            continue
        count = inv.get("Count")
        goal = inv.get("Goal")
        vs_infested = bool(
            re.search(
                r"infest", str((inv.get("DefenderMissionInfo") or {}).get("faction", "")), re.I
            )
            or re.search(r"infest", str(inv.get("Faction", "")), re.I)
        )
        at_pct = None
        if type(count) in (int, float) and type(goal) in (int, float) and goal > 0:
            ratio = count / goal
            if math.isfinite(ratio):
                at_pct = max(0.0, min(100.0, (1 + ratio) * (100 if vs_infested else 50)))
        reported = inv.get("completion")
        if at_pct is None and type(reported) in (int, float) and 0 <= reported <= 100:
            at_pct = reported
        vs_pct = 100.0 - at_pct if at_pct is not None else None
        synth: list[str] = []

        def _side(faction_key: str, reward_key: str) -> dict:
            reward = inv.get(reward_key) or {}
            if isinstance(reward, list):  # 无奖励时 DE 给 [] 而不是 {}
                reward = {}
            facts = _reward_facts(reward)
            parts: list[str] = []
            for path, cnt in zip(facts["items"], facts["counts"]):
                name, _synth = item_name_opt_ex(path)
                if name is None:
                    name = _prettify(path)
                elif _synth:
                    synth.append(name)
                if not name:
                    continue
                parts.append(f"{name}" + (f" ×{cnt}" if cnt > 1 else ""))
            credits = reward.get("credits")
            if credits:
                parts.append(credits_text(credits))
            code = inv.get(faction_key, "")
            # 同时留一份原始代码：显示层要按平台（国际服/国服）换译名体系
            return {
                "faction": faction_name(code),
                "faction_code": code,
                "items": parts,
                "reward": facts,
            }

        key = inv.get("LocTag") or ""
        params = _script_parameters(inv)
        source = raw.get("source", "de")
        localized = _tc_event_text(key, "", params)[0] if i18n.uses_tc_pack() else text_cn(key)
        original = inv.get("description") or ""
        out.append(
            {
                "id": _oid(inv.get("_id")),
                "node": _node_name(inv.get("Node", "")),
                "desc": _bind_script_text(localized or original or _prettify(key), params),
                "desc_source": "client"
                if localized
                else source
                if original
                else "asset"
                if key
                else "",
                **_event_identity(source, inv.get("asset_id") or key, key, params),
                "attacker": _side("Faction", "AttackerReward"),
                "defender": _side("DefenderFaction", "DefenderReward"),
                "attacker_pct": at_pct,
                "defender_pct": vs_pct,
                "completion": at_pct,
                "count": count,
                "goal": goal,
                "vsInfestation": vs_infested,
                "activation": _iso_of(inv, "Activation"),
                "expiry": "",
                # 合成译名清单（如「奥罗金催化剂蓝图」）：卡面据此加注脚
                "synthetic": sorted(set(synth)),
            }
        )
    # 与游戏内一致：按「争夺最激烈」排序（越接近 50/50 越靠前）
    out.sort(
        key=lambda x: abs(x["attacker_pct"] - 50) if x["attacker_pct"] is not None else math.inf
    )
    return out


def _news_message(msgs: dict) -> str:
    """从 Events.Messages 里挑出可读文案：官方简中 > 英文 > 语言键解析。

    ⚠️ 只接受 zh / zh-hans / en 三种语言：DE 的社区公告会同时下发十几种语言的
    全句（波兰语、法语、西语…），旧实现「取不到 en 就取任意一种」，
    于是界面上一半是看不懂的欧洲语言。宁可少一条，也不要乱码。
    """
    # 英文模式只取英文：没有英文的公告（如只面向中文玩家的通知）宁可不显示，也不夹中文
    order = ("en",) if i18n.is_en() else ("zh", "zh-hans", "en")
    for code in order:
        raw = (msgs.get(code) or "").strip()
        if not raw:
            continue
        if not raw.startswith("/Lotus/"):
            return raw
        zh = language_text_zh(raw)
        if zh:
            return zh
        en = language_text(raw)[0]
        if en:
            return en
    return ""


def _parse_news(raw: dict) -> list[dict]:
    out = []
    for e in raw.get("Events") or []:
        msgs = {m.get("LanguageCode"): m.get("Message") for m in e.get("Messages") or []}
        provenance = {}
        if i18n.uses_tc_pack():
            text, actual = _tc_news_message(msgs)
            provenance = {"message_language": actual, "message_source": "de"}
        else:
            text = _news_message(msgs)
        if not text:
            continue
        out.append(
            {
                "id": _oid(e.get("_id")),
                "message": text,
                "link": e.get("Prop", ""),
                "date": _iso_of(e, "Date"),
                "priority": bool(e.get("Priority")),
                "community": bool(e.get("Community")),
                **provenance,
            }
        )
    out.sort(key=lambda n: (n["date"], n["priority"]), reverse=True)
    return out


def _tc_news_message(messages, original=""):
    for language in ("tc", "zh-hant", "zh-tw", "en"):
        raw = messages.get(language)
        if not isinstance(raw, str) or not (raw := raw.strip()):
            continue
        if raw.startswith("/Lotus/Language/"):
            localized = term(raw, "text")
            if localized.resolved_locale:
                return localized.text, localized.resolved_locale
        else:
            return raw, "en" if language == "en" else "tc"
    return original.strip(), "unknown"


def _tc_event_text(value: str, upstream_language: str, parameters=None) -> tuple[str, str]:
    if value.startswith("/Lotus/Language/"):
        resolved = term(value, "text", parameters=parameters)
        if resolved.resolved_locale == "tc":
            return resolved.text, "tc"
        if value in _EVENT_TEXT_TC:
            return _EVENT_TEXT_TC[value], "tc"
        return (resolved.text, resolved.resolved_locale) if resolved.resolved_locale else ("", "")
    return value.strip(), upstream_language if value.strip() else ""


_GOAL_KEYS = {
    "HeatFissure": (
        "/Lotus/Language/G1Quests/HeatFissuresEventName",
        "/Lotus/Language/G1Quests/HeatFissuresEventDesc",
    ),
    "GhoulEmergence": (
        "/Lotus/Language/GameModes/RecurringGhoulAlert",
        "/Lotus/Language/GameModes/RecurringGhoulAlertDesc",
    ),
    "WaterFight": ("/Lotus/Language/Alerts/TacAlertWaterFight", ""),
    "RoadToTauEvent": (
        "/Lotus/Language/TauPrologue/RoadToTauEventName",
        "/Lotus/Language/TauPrologue/RoadToTauShortEventDesc",
    ),
}


def _goal_text(tag, title, description, source, parameters, *, title_key="", description_key=""):
    key, desc_key = _GOAL_KEYS.get(tag, ("", ""))
    key = title_key or key
    desc_key = description_key or desc_key
    if title.startswith("/Lotus/Language/"):
        key = title
    if description.startswith("/Lotus/Language/"):
        desc_key = description
    title_source = desc_source = source
    original = (title if key != title else "", description if desc_key != description else "")
    if i18n.uses_tc_pack():
        name, name_language = _tc_event_text(key, "", parameters)
        desc, desc_language = _tc_event_text(desc_key, "", parameters)
        if name:
            title_source = "client"
        else:
            name, name_language = _tc_event_text(
                original[0], "en" if source == "community" else "unknown"
            )
        if desc:
            desc_source = "client"
        else:
            desc, desc_language = _tc_event_text(
                original[1], "en" if source == "community" else "unknown"
            )
        if not name:
            name = desc or _prettify(tag) or ui("term.missing")
            name_language = desc_language if desc else ""
            title_source = desc_source if desc else "asset"
    else:
        if source == "de":
            name = text_cn(title or key)
            desc = text_cn(description or desc_key)
            title_source = "client" if key and name else "asset"
            desc_source = "client" if desc_key and desc else ""
            raw_name = name or desc or _prettify(tag) or ("Event" if i18n.is_en() else "活动")
            name = (_load("events_zh.json") or {}).get(raw_name) or raw_name
        else:
            name, desc = _community_text(title), _community_text(description)
            if i18n.is_en() or tag == "RoadToTauEvent":
                if localized_title := text_cn(key):
                    name, title_source = localized_title, "client"
                if localized_desc := text_cn(desc_key):
                    desc, desc_source = localized_desc, "client"
        if not i18n.is_en() and desc_key:
            if localized_desc := language_text_zh(desc_key):
                desc, desc_source = localized_desc, "client"
            elif desc_key in _EVENT_TEXT_ZH and not _CJK_RE.search(desc or ""):
                desc, desc_source = _EVENT_TEXT_ZH[desc_key], "reviewed"
        lang = i18n.current_lang()
        name_language, desc_language = lang, lang if desc else ""
    name = _bind_script_text(name, parameters)
    desc = _DT_TAG_SUB.sub("", _bind_script_text(desc, parameters)).strip()
    if name and desc.startswith(name):
        desc = desc[len(name) :].strip(" ：:")
        if source == "de":
            desc = desc.split("获取地点")[0].strip()
    return {
        "name": name,
        "desc": desc,
        "name_language": name_language,
        "desc_language": desc_language,
        "title_source": title_source,
        "desc_source": desc_source if desc else "",
        "description_key": desc_key,
        **_event_identity(source, key or tag, key, parameters),
    }


def community_news(rows: list) -> list[dict]:
    """优先选社区整包附带的当前语言文案，保留只有英文的公告。"""
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        translations = row.get("translations")
        msgs = {
            code: value
            for code, value in (translations.items() if isinstance(translations, dict) else ())
            if isinstance(value, str)
        }
        provenance = {}
        if i18n.uses_tc_pack():
            original = row.get("message")
            message, actual = _tc_news_message(msgs, original if isinstance(original, str) else "")
            provenance = {"message_language": actual, "message_source": "community"}
        elif not msgs.get("en", "").strip() and isinstance(row.get("message"), str):
            msgs["en"] = row["message"]
        if not i18n.uses_tc_pack():
            message = _news_message(msgs)
        if message:
            out.append(
                dict(
                    row,
                    message=message,
                    date=row.get("date") or "",
                    priority=bool(row.get("priority")),
                    community=bool(row.get("community") or row.get("isCommunity")),
                    **provenance,
                )
            )
    out.sort(key=lambda n: (n.get("date") or "", bool(n.get("priority"))), reverse=True)
    return out


# ProjectPct 三个分量：0=巴罗尔巨人战舰(Grineer) 1=利刃豺狼舰队(Corpus)
#                    2=DE 从未公开说明的第三项（恒为 0）
# 名称取自 DE 官方简中（「巴罗尔巨人战舰即将来袭」/「获取地点：利刃豺狼舰队活动期间木星和海王星」）。
# 机制：入侵任务的胜方会累积全服「建造进度」，Grimeer 计入巴罗尔巨人战舰、Corpus 计入利刃豺狼舰队；
#      满 100% 触发 3 天的战术警报，该阵营会攻击一座中继站；全服把舰体完整度打到 0% 即结束，
#      建造进度随之归零。
_PROJECT_EVENT_EN = {"战舰破坏": "Fomorian Sabotage", "利刃豺狼舰队": "Razorback Armada"}
_PROJECT_KEYS = [
    ("巴罗尔巨人战舰", "Balor Fomorian", "Grineer", "战舰破坏"),
    ("利刃豺狼舰队", "Razorback Armada", "Corpus", "利刃豺狼舰队"),
    ("未知项目", "", "", ""),
]


_PROJECT_LANG_KEYS = {
    "Balor Fomorian": (
        "/Lotus/Language/G1Quests/FomorianRevengeBattleName",
        "/Lotus/Language/Menu/Profile_SabotageEvent",
    ),
    "Razorback Armada": (
        "/Lotus/Language/Menu/CorpusRazorbackProject",
        "/Lotus/Language/Menu/CorpusRazorbackProject",
    ),
}


def _construction_project_name(en: str, zh: str) -> str:
    if i18n.uses_tc_pack():
        pair = _PROJECT_LANG_KEYS.get(en)
        return language_term(pair[0]).text if pair else ui("term.missing")
    return en or zh if i18n.is_en() else zh


def _construction_project_event(en: str, event: str) -> str:
    if i18n.uses_tc_pack():
        pair = _PROJECT_LANG_KEYS.get(en)
        return language_term(pair[1]).text if pair else ui("term.missing")
    return _PROJECT_EVENT_EN.get(event, event) if i18n.is_en() else event


def _parse_construction(raw: dict, now_ms: Optional[int] = None) -> dict:
    """舰队建造进度 + 进行中的袭击事件。

    Returns:
        ``{"projects": [{name, en, faction, event, pct}], "assaults": [...]}``；
        无数据时返回 ``{}``。
    """

    def percent(value, maximum):
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        return number if not isinstance(value, bool) and 0 <= number <= maximum else None

    pct = raw.get("ProjectPct")
    pct = pct if isinstance(pct, list) else []
    projects = []
    for i, (name, en, faction, event) in enumerate(_PROJECT_KEYS):
        if i >= len(pct):
            break
        val = percent(pct[i], 100)
        if not val:
            continue  # 进度为 0 的项没有展示价值
        projects.append(
            {
                "name": _construction_project_name(en, name)
                if en or i18n.current_lang() == "zh"
                else ui("construction.unnamed_project", number=i + 1),
                "en": en,
                "faction": faction,
                "event": _construction_project_event(en, event)
                if en or i18n.current_lang() == "zh"
                else ui("construction.unnamed_event"),
                "pct": val,
                "project_number": i + 1,
                "source": "de",
            }
        )

    # 进行中的袭击：DE 在这些事件里下发带 HealthPct/VictimNode 的 Goal
    assaults = []
    for g in raw.get("Goals") or []:
        if not isinstance(g, dict) or "VictimNode" not in g:
            continue
        if now_ms is not None and not _in_window(g, now_ms):
            continue
        tag = json.dumps(g, ensure_ascii=False)
        hit = next(
            (
                p
                for p in _PROJECT_KEYS
                if p[1] and p[1].lower().replace(" ", "") in tag.lower().replace(" ", "")
            ),
            None,
        )
        if hit is None:
            continue
        assaults.append(
            {
                "name": _construction_project_name(hit[1], hit[0]),
                "en": hit[1],
                "victim": _node_name(g.get("VictimNode") or ""),
                "health": percent(g.get("HealthPct"), 1),
                "expiry": _iso(_ms(g.get("Expiry"))),
            }
        )
    return {"projects": projects, "assaults": assaults} if pct or assaults else {}


# ---------------------------------------------------------------------------
# 九重天 / 活动 / 武形秘仪 / 阿耶兑换 / 氏族奖励 / 商城折扣
# ---------------------------------------------------------------------------

# 武形秘仪模式（DE 内部名 -> 游戏内官方中文）
PVP_MODE_CN = {
    "PVPMODE_SPEEDBALL": "月动球",
    "PVPMODE_LUNARO": "月动球",
    "PVPMODE_CAPTURETHEFLAG": "中枢捕获",
    "PVPMODE_TEAMDEATHMATCH": "团队歼灭",
    "PVPMODE_DEATHMATCH": "歼灭",
    "PVPMODE_ANNIHILATION": "歼灭",
    "PVPMODE_TEAMANNIHILATION": "团队歼灭",
    "PVPMODE_FACEOFF": "对峙",
    "PVPMODE_ALL": "全部模式",
    "PVPMODE_NONE": "不限",
}

PVP_MODE_EN = {
    "PVPMODE_SPEEDBALL": "Lunaro",
    "PVPMODE_LUNARO": "Lunaro",
    "PVPMODE_CAPTURETHEFLAG": "Capture the Cephalon",
    "PVPMODE_TEAMDEATHMATCH": "Team Annihilation",
    "PVPMODE_DEATHMATCH": "Annihilation",
    "PVPMODE_ANNIHILATION": "Annihilation",
    "PVPMODE_TEAMANNIHILATION": "Team Annihilation",
    "PVPMODE_FACEOFF": "Team Annihilation",
    "PVPMODE_ALL": "All Modes",
    "PVPMODE_NONE": "Any Mode",
}


def pvp_mode_name(code: str) -> str:
    table = PVP_MODE_EN if i18n.is_en() else PVP_MODE_CN
    return table.get(code, code)


# 九重天虚空风暴等级（VoidT1..T4 = 面纱/冥王/海王/火卫二 等，按 DE 内部层数）
VOIDSTORM_TIER_CN = {"VoidT1": "T1", "VoidT2": "T2", "VoidT3": "T3", "VoidT4": "T4"}


def conclave_text(en: str) -> str:
    """武形秘仪挑战英文描述 -> 中文（词库没有时回落英文）。"""
    if not en:
        return ""
    return (_load("conclave_zh.json") or {}).get(en, en)


def _parse_void_storms(raw: dict, now_ms: int) -> list[dict]:
    """九重天虚空风暴（已过期条目**过滤**，按真实剩余毫秒排序）。

    ★ 2026-09-27（审核 §三）：DE 会保留下发**上一批已结束**的 VoidStorms
    （线上实测 12 条 = 两批，各 6 条、存活 90 分钟、相隔 60 分钟）。旧实现
    ① 不过滤 ⇒ 过期条目显示「剩 0s」；② 按**格式化字符串**排序 ⇒ `"0s" < "52m 18s"`
    把过期条目排到每组最前（与用户截图逐项吻合）。现在：过期即丢弃，
    排序改按真实剩余毫秒升序。
    """
    out = []
    for s in raw.get("VoidStorms") or []:
        node = s.get("Node") or ""
        end = _ms(s.get("Expiry"))
        if not _in_window(s, now_ms):
            continue
        left_ms = (end or now_ms) - now_ms
        code = s.get("MissionType") or ""
        mission, mission_key = fissure_mission(node, code)
        out.append(
            {
                "node": node,
                "nodeKey": node,
                "nodeCn": _node_name(node) if node else "?",
                "missionType": mission,
                "missionKey": mission_key,
                "missionCode": code,
                "tier": VOIDSTORM_TIER_CN.get(
                    s.get("ActiveMissionTier", ""), s.get("ActiveMissionTier", "")
                ),
                "expiry": _iso(end),
                "timeLeft": _fmt_left(left_ms),
                "_msLeft": left_ms,  # 排序用（真实剩余毫秒，别拿字符串排）
            }
        )
    out.sort(key=lambda x: x["_msLeft"])
    return out


def _parse_goals(raw: dict, now_ms: int) -> list[dict]:
    """限时活动（Thermia Fractures / 三伏天 / 尸鬼净化 / 瘟疫之星 …）。

    DE 的 Goal 有 ``GracePeriod``（结算宽限期）：活动本体 ``Expiry`` 到期后，
    宽限期内仍会下发该条目。旧实现一律按 ``Expiry`` 过滤，于是刚结束的三伏天
    直接从列表里消失（玩家反馈「活动是不是漏了三伏天」）。现在保留宽限期内的
    条目并标记 ``ended``，由显示层写「已结束」。
    """
    out = []
    for g in raw.get("Goals") or []:
        end = _ms(g.get("Expiry"))
        grace = _ms(g.get("GracePeriod"))
        last = "GracePeriod" if grace is not None and (end is None or grace > end) else "Expiry"
        if not _in_window(g, now_ms, end_key=last):
            continue
        text = _goal_text(
            g.get("Tag") or "",
            g.get("Desc") or "",
            g.get("ToolTip") or "",
            "de",
            _script_parameters(g),
        )
        rw = g.get("Reward") or {}
        reward = _reward_facts(rw)
        rewards = [item_name(i) for i in (rw.get("items") or [])]
        for ci in rw.get("countedItems") or []:
            rewards.append(f"{item_name(ci.get('ItemType', ''))} ×{ci.get('ItemCount', '')}")
        if reward["credits"]:
            rewards.append(credits_text(reward["credits"]))
        rewards = [r for r in rewards if r and r != "?"]
        out.append(
            {
                "tag": g.get("Tag") or "",
                "faction": faction_name(g.get("Faction") or "") if g.get("Faction") else "",
                "node": _node_name(g.get("Node") or "") if g.get("Node") else "",
                "count": g.get("Count"),
                "goal": g.get("Goal"),
                "expiry": _iso(end),
                "grace": _iso(grace) if grace else "",
                "ended": end is not None and end <= now_ms,
                "timeLeft": _fmt_left((end or now_ms) - now_ms),
                "_endMs": end or 0,
                "rewards": rewards,
                "reward": reward,
                **text,
            }
        )
    # 进行中的排前面，其余按剩余时间
    # ★ 2026-10-11：按**真实到期毫秒**排序（旧写法拿 timeLeft 字符串排，"254h" < "54m"）
    out.sort(key=lambda e: (e["ended"], e["_endMs"] or float("inf")))
    return out


_CONCLAVE_CHALLENGE_KEYS = {
    "GameModeWins": "GameModeWins",
    "GameModeComplete": "GameModeComplete",
    "OtherChallengeCompleteANY": "OtherChallengeCompleteANY",
    "MatchCompleteEASY": "GameModeWins",
    "FlagCaptureMEDIUM": "FlagCapture",
    "KillsStreakHARD": "KillStreak",
    "KillsHeadShotsEASY": "KillsHeadShots",
    "KillsPrimaryEASY": "KillsPrimary",
    "KillsPowerHARD": "KillsPower_AtOnce",
    "SpeedballStealsHARD": "SpeedballStealsHARD",
}

_CONCLAVE_MODE_KEYS = {
    "PVPMODE_SPEEDBALL": "SB_Title",
    "PVPMODE_LUNARO": "SB_Title",
    "PVPMODE_CAPTURETHEFLAG": "CTF_Title",
    "PVPMODE_TEAMDEATHMATCH": "TDM_Title",
    "PVPMODE_TEAMANNIHILATION": "TDM_Title",
    "PVPMODE_DEATHMATCH": "DM_Title",
    "PVPMODE_ANNIHILATION": "DM_Title",
}


def _conclave_tc_mode(code: str) -> str:
    if key := _CONCLAVE_MODE_KEYS.get(code):
        return language_term("/Lotus/Language/Game/" + key).text
    return ui("conclave.mode_all" if code == "PVPMODE_ALL" else "conclave.mode_any")


def _conclave_language_key(path):
    ref = path.rsplit("/", 1)[-1].removeprefix("PVPTimedChallenge")
    key = _CONCLAVE_CHALLENGE_KEYS.get(ref)
    return f"/Lotus/Language/Challenges/Challenge_PVPTimedChallenge_{key}_Desc" if key else ""


def _conclave_asset_path(value):
    title = str(value or "").replace(" ", "")
    if title.startswith("/Lotus/PVPChallengeTypes/"):
        return title
    return "/Lotus/PVPChallengeTypes/" + title if title.startswith("PVPTimedChallenge") else ""


def _conclave_tc_challenge(path: str, value) -> str:
    ref = path.rsplit("/", 1)[-1].removeprefix("PVPTimedChallenge")
    if key := _conclave_language_key(path):
        return term(
            key,
            "text",
            parameters={"ScriptParamValue": value},
        ).display()
    if ref in {"SpeedballGoalsEASY", "WeeklyStandardSet"}:
        return ui("conclave.challenge_" + ("goals" if ref == "SpeedballGoalsEASY" else "weekly"))
    return ui("term.missing")


def _parse_conclave(raw: dict, now_ms: int) -> list[dict]:
    """武形秘仪每日/每周挑战。"""
    out = []
    for c in raw.get("PVPChallengeInstances") or []:
        ref = c.get("challengeTypeRefID") or ""
        en, _ = language_text(ref)
        params = _script_parameters(c)
        val = params.get("ScriptParamValue")
        cat = (c.get("Category") or "").upper()
        out.append(
            {
                "id": _oid(c.get("_id")),
                **_event_identity("de", ref, _conclave_language_key(ref), params),
                "desc_source": "client" if _conclave_language_key(ref) or en else "asset",
                "mode_code": c.get("PVPMode") or "",
                "mode": _conclave_tc_mode(c.get("PVPMode", ""))
                if i18n.uses_tc_pack()
                else pvp_mode_name(c.get("PVPMode", "")),
                "text": _conclave_tc_challenge(ref, val)
                if i18n.uses_tc_pack()
                else conclave_text(en)
                if en
                else _prettify(ref),
                "value": None
                if i18n.uses_tc_pack()
                and ref.rsplit("/", 1)[-1].removeprefix("PVPTimedChallenge")
                in _CONCLAVE_CHALLENGE_KEYS
                else val,
                "cat": ui(
                    "conclave.category_weekly" if "WEEKLY" in cat else "conclave.category_daily"
                ),
                "expiry": _iso_of(c, "endDate"),
            }
        )
    out.sort(key=lambda x: (x["cat"] != ui("conclave.category_daily"), x["mode"]))
    return out


def _vault_kind(path: str) -> str:
    """Prime 出库条目的类别 —— 供「出库」指令分组用。

    依据 DE 资产路径段判断，比按显示名猜可靠：
      ``/Powersuits/``   战甲
      ``/Weapons/``      武器（主 / 副 / 近战）
      ``sentinel``       守护与守护武器
      ``/Projections/``  遗物
      ``/Packages/``     组合包 / 饰品套装
      其他有效资产路径    飞船装饰（摇头娃娃）、披饰等
      缺失或无效路径      身份待确认
    """
    if not re.fullmatch(r"/Lotus(?:/[\w-][\w.-]*)+", path, re.IGNORECASE):
        return "unknown"
    p = path.lower()
    if "/powersuits/" in p:
        return "frame"
    if "/weapons/" in p:
        return "weapon"
    if "sentinel" in p:
        return "sentinel"
    if "/projections/" in p:
        return "relic"
    if "/packages/" in p:
        return "pack"
    return "other"


def _parse_prime_vault(raw: dict, now_ms: int) -> dict:
    """御品阿耶精华 / Prime 重生（Varzia 商店）。

    ``Manifest`` = 本期在售，``EvergreenManifest`` = 常驻。
    条目价格字段有 ``PrimePrice``（御品阿耶）与 ``RegularPrice``（普通阿耶）两种，
    **都可能缺省**（遗物类条目就没有 PrimePrice）——旧实现 price 为空时只写
    「阿耶精华」不带数量，看起来像少了数据；这里统一兜底为 1。
    组合包（``MPV*SinglePack``）之前因为查不到名字被整条丢弃，
    现在经 ``_prime_pack_name`` 补齐（见该函数）。
    """
    unnamed: list[str] = []

    def _rows(src: list) -> list[dict]:
        out = []
        for it in src or []:
            it = it if isinstance(it, dict) else {}
            raw_path = it.get("ItemType")
            path = raw_path.strip() if isinstance(raw_path, str) else ""
            kind = _vault_kind(path)
            relic = drops.relic_asset_identity(path) if kind == "relic" else {}
            if relic:
                from .formatters import relic_asset_name

                nm = relic_asset_name(relic["era"], relic["category"])
            elif kind == "relic":
                nm = term(path, "name").text
            elif kind == "unknown":
                nm = None
            else:
                nm = item_name_opt(path)
            if not nm:
                # ★ 2026-10-11：词表没有的条目（如新组合包 MPVProteaPrimeSinglePack —— DE 简中
                #   词表与 browse.wf 镜像都还没有 PrimePacks/MPVProteaSinglePackName）**不再丢弃**：
                #   用路径美化名 +「（未收录）」显示，并计数给卡面注脚（旧写法 continue
                #   让 2026-10-11 实测 9 件（本期 2 + 常驻 7）静默消失，可兑换总数少算）。
                nm = (
                    ui("term.missing")
                    if kind in {"relic", "unknown"}
                    else ui("resurgence.unlisted", name=_prettify(path))
                )
                unnamed.append(nm)
            price = it.get("PrimePrice")
            prime = True
            if price is None:
                price = it.get("RegularPrice")
                prime = price is None  # 两种价格都没有 -> 默认 1 御品阿耶
            out.append(
                {
                    "name": nm,
                    "path": path,
                    "kind": kind,
                    **({"relic_key": None, **relic} if kind == "relic" else {}),
                    "prime": int(price if price is not None else 1),
                    "prime_currency": prime,
                }
            )
        return out

    visits = raw.get("PrimeVaultTraders") or []
    pv = _current_entry(visits, now_ms)
    if not pv:
        previous = max(
            (
                row
                for row in visits
                if isinstance(row, dict)
                and (end := _ms(row.get("Expiry"))) is not None
                and end <= now_ms
            ),
            key=lambda row: _ms(row["Expiry"]),
            default={},
        )
        evergreen = _rows(previous.get("EvergreenManifest"))
        return {"items": [], "evergreen": evergreen, "unnamed": unnamed} if evergreen else {}
    manifest = pv.get("Manifest")
    if not isinstance(manifest, list):
        raise ValueError("DE 阿耶货单缺失或格式错误")
    items = _rows(manifest)
    evergreen = _rows(pv.get("EvergreenManifest"))
    # —— 下一期 ——
    # ★ 坑：``ScheduleInfo`` 是**历史 + 未来的完整排期表**（实测 55 条，
    #   最早可追到 2022-11），而**当前期自己也在里面**、且它的 Expiry 同样是
    #   未来时间。旧实现取「第一个 Expiry > now 的条目」，取到的正是当前期，
    #   于是卡片上「下一期」显示的就是本期数据（维护者 2026-09-17 反馈）。
    #   正解：把未来条目按 Expiry 升序排，**跳过与顶层 Expiry 相同的那条**
    #   （= 当前期），再取第一条才是真正的下一期；它的开启时间就是当前期结束。
    cur_exp = _ms(pv.get("Expiry"))
    upcoming = sorted(
        (
            (exp, row)
            for row in pv.get("ScheduleInfo") or []
            if isinstance(row, dict)
            and (exp := _ms(row.get("Expiry"))) is not None
            and exp > max(now_ms, cur_exp or now_ms)
        ),
        key=lambda t: t[0],
    )
    nxt, nxt_exp, placeholder = "", None, False
    for exp, s in upcoming:
        if exp != upcoming[0][0]:
            break
        name = item_name_opt(s.get("FeaturedItem") or "") or ""
        if not name:
            # 有排期条目、但 DE 没写内容（实测下一条的 FeaturedItem 是空串）
            placeholder = True
            continue
        nxt, nxt_exp = name, cur_exp or exp
        break
    end = _ms(pv.get("Expiry"))
    return {
        "expiry": _iso(end),
        "timeLeft": _fmt_left((end or now_ms) - now_ms),
        "items": items,
        "evergreen": evergreen,
        "next": nxt,
        "next_expiry": _iso(nxt_exp) if nxt_exp else "",
        "next_left": _fmt_left(nxt_exp - now_ms) if nxt_exp else "",
        # 「有下一轮排期但 DE 未公布内容」与「完全没有下一期数据」是两回事：
        # 前者还能告诉用户下一轮何时开启，后者只能说数据没下发。
        "next_unannounced": bool(not nxt and placeholder),
        "next_open": _iso(cur_exp) if cur_exp else "",
        "unnamed": unnamed,
    }


def _parse_clan_rewards(raw: dict, now_ms: int) -> list[dict]:
    """每周氏族组队奖励加成（按区域）。"""
    out = []
    for w in raw.get("WeeklyVaultBonusRewards") or []:
        raw_region = (w.get("BonusRegion") or "").rsplit("/", 1)[-1]
        rws = []
        for r in w.get("Rewards") or []:
            rws.append(
                {
                    "points": r.get("PointThreshold"),
                    "name": item_name(r.get("Reward", "")),
                    "count": r.get("ItemCount"),
                }
            )
        out.append(
            {
                "week": w.get("WeekCount"),
                "region": planet_name(raw_region) or "?",
                "rewards": rws,
            }
        )
    return out


def _parse_flash_sales(raw: dict, now_ms: int) -> list[dict]:
    """游戏内商店在售礼包。"""
    out = []
    for s in raw.get("FlashSales") or []:
        if not s.get("ShowInMarket"):
            continue
        end = _ms(s.get("EndDate"))
        out.append(
            {
                "name": item_name(s.get("TypeName", "")),
                "start": _iso(_ms(s.get("StartDate"))),
                "end": _iso(end),
                "timeLeft": _fmt_left((end or now_ms) - now_ms),
                "_endMs": end or 0,
            }
        )
    # ★ 2026-10-11：按**到期时间戳**排序（旧写法按 timeLeft 字符串排：
    #   "1000h …" < "23h …" < "9m …"，顺序与剩余时间无关）
    out.sort(key=lambda x: x["_endMs"] or float("inf"))
    return out


def _syndicate_display(tag: str) -> str:
    table = {
        "CetusSyndicate": "Ostrons",
        "SolarisSyndicate": "Solaris United",
        "EntratiSyndicate": "Entrati",
        "EntratiLabSyndicate": "EntratiLab",
        "HexSyndicate": "HexCity",
        "HoldfastSyndicate": "Holdfasts",
        "TauFornaxSyndicate": "TauFornax",
    }
    return table.get(tag, "")


_TIER_RE = re.compile(r"Tier([A-F])", re.I)


def _load_job_names() -> dict:
    # DATA_DIR 指向 core/data/de，任务名表在上层 core/data/ 下。
    # 早期写成 DATA_DIR.parent / "data" 会多拼一层 data（core/data/data/...），
    # 导致文件不存在、表恒为空，所有赏金阶段只剩等级没有任务名。
    p = Path(__file__).resolve().parent / "data" / "bounty_job_names.json"
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            pass
    return {}


def _load_job_meta() -> dict:
    """DE 官方导出重建的赏金表（``core/data/de/bounty_jobs_zh.json``）。

    键是 jobType 资产路径（小写），值是 ``{name, desc, stages, final}``：

      * ``name``  官方赏金名（旧表 ``bounty_job_names.json`` 里
        「Dirt Unit / Dog Boards / Served Cold」这类英文条目在这里都有中文名）
      * ``desc``  目标描述
      * ``final`` 末阶段遭遇战代码列表 —— 赏金的任务类型取它（DE 的 job
        只有资产路径、没有节点，拿不到节点级任务类型）
      * ``stages`` 阶段数
    """
    return _load("bounty_jobs_zh.json")


_JOB_NAMES = _load_job_names()


def _job_meta() -> dict:
    """按当前显示语言取赏金元数据表（英文模式读 bounty_jobs_en.json）。"""
    return _load_job_meta() or {}


def _job_names() -> dict:
    """旧的英→中赏金名兜底表；英文模式不用（DE 原名本身就是英文）。"""
    return {} if i18n.is_en() else _JOB_NAMES


# ---------------------------------------------------------------------------
# 金星「深矿」钢铁之路档 —— **社区观测**登记（2026-09-26）
# ---------------------------------------------------------------------------
# 用户实测：金星共 8 档，而 DE worldState 的 SolarisSyndicate.Jobs **只下发 7 档**，
# 缺「深矿：企业重组（钢铁之路）130-140」。三方排查（都是实测）：
#   · DE worldState  ✗ 只有 7 个 job
#   · oracle `VenusJobManifest.json` ✗ 无 130 档
#   · DE 公开导出 `ExportBounties.json` / `ExportSyndicates.json` ✗ 无 Deepmine/Enterprise/130
#     （`ExportSyndicates` 里的 Nokko 命中是「夜帽追思」阵营，不是深矿 job）
# 所以按维护者要求**硬编登记**：口径与其余 7 档完全一致（等级区间 / 奖励池 / 任务名），
# 奖励取 **DE 公开导出的钢铁版表** `NokkoColonyRewardsSteel{,B,C}`
# （`bounty_pools.json` 的「深矿·企业重组·钢铁」，构建脚本
#  `scripts/build_nokko_sp_pool.py`；普通版 `NokkoColonyRewards*` 是另一套更低的数值，
#  两套的差别实测：现金匣 ×1/5,000×3 vs **×2/×3**、内融核心 1000/2000 vs **3500/4000**
#  —— 与用户提供的沃沃截图逐项一致的是**钢铁版**，2026-09-26 据此更正）。
# 中文名取自**官方简中表**（`/Lotus/Language/NokkoColony/LocationName`=深矿、`Job2Name`=企业重组）。
# ⚠️ 来源=社区观测，**不是 DE 下发的数据**：`source` 字段随卡面注明，便于区分与复核。
# ★ 2026-09-26 二次更正（用户实测 + 沃沃对拍）：**任务名是轮换的** —— 沃沃 10:51 显示
# 「深矿 解放小动物（钢铁之路）」，而用户 10:5x 的截图是「企业重组」；官方导出里
# `NokkoColonyRewards{A,B,C}` 三张表**就是三个任务**（实测部件对与资源一一对应）：
#   A = 解放小动物（FungusHeart 心肌菌孢子 + 机体/枪机）
#   B = 企业重组  （CoolantItem 热能软泥 + 系统/枪管）← 旧池取自这张
#   C = 花园除草  （VenusCoconut 葛嘉里菌孢子 + 头部神经光元/枪托）
# DE 不下发「当前是哪一档」⇒ 卡面**不写死任务名**（改「深矿（钢铁之路）」），
# 并在注脚说明轮换；奖励仍列钢铁版三表合并（对未知轮换是超集，见 build_nokko_sp_pool.py）。
def _solaris_supplement_job(entry: dict) -> dict:
    """社区观测补档：英文与繁中模式换成官方地名与钢铁之路名称（NokkoColony/LocationName）。"""
    job = dict(
        entry,
        **{key: value for key, value in _event_identity("community").items() if key not in entry},
    )
    if i18n.uses_tc_pack():
        place = language_term("/Lotus/Language/NokkoColony/LocationName").text
        hard = language_term("/Lotus/Language/Labels/HardMode").text
        name = ui("bounty.solaris_sp_name", place=place, hard=hard)
        job["jobType"] = name
        job["_jobName"] = name
        return job
    if i18n.is_en():
        place = language_text_zh("/Lotus/Language/NokkoColony/LocationName") or "Deepmines"
        job["jobType"] = f"{place} (Steel Path)"
        job["_jobName"] = f"{place} (Steel Path)"
    return job


SOLARIS_SUPPLEMENT_JOBS: tuple[dict, ...] = (
    {
        "jobType": "深矿 企业重组（钢铁之路）",
        "jobTypeKey": "NokkoColonyEnterpriseSP",
        "isNarmer": False,
        "enemyLevels": [130, 140],
        "standingStages": [],
        "masteryReq": None,
        "rewardTable": "NokkoColonyRewardsSteel",
        "_jobName": "深矿（钢铁之路）",
        "_jobDesc": "",
        "_jobFinal": [],
        "_jobStages": 0,
        "source": "community",
    },
)


def adapt_community_syndicate_missions(rows: list[dict]) -> list[dict]:
    """把社区赏金字段转换为卡面契约；只凭精确任务标识关联官方元数据。

    社区 id 是资产末段加时间戳。普通/合一众可能同名，必须同时核对
    地区和奖励表分支；未知任务保留社区名称，不猜任务类型或奖励轮次。
    """
    regions = {
        "CetusSyndicate": "/eidolon/jobs/",
        "SolarisSyndicate": "/venus/jobs/",
        "EntratiSyndicate": "/infestedmicroplanet/jobs/",
    }
    syndicate_keys = {
        "Ostrons": "CetusSyndicate",
        "Solaris United": "SolarisSyndicate",
        "Entrati": "EntratiSyndicate",
        "The Holdfasts": "ZarimanSyndicate",
        "Cavia": "EntratiLabSyndicate",
        "The Hex": "HexSyndicate",
        "Fornax Alliance": "TauFornaxSyndicate",
    }
    result = deepcopy(rows)
    for syndicate in result:
        raw_key = syndicate.get("syndicateKey") or ""
        key = (
            syndicate_keys.get(raw_key) or syndicate_keys.get(syndicate.get("syndicate")) or raw_key
        )
        syndicate["syndicateKey"] = key
        region = regions.get(key)
        jobs = syndicate.get("jobs") or []
        for job in jobs:
            if any(
                job.get("jobTypeKey") == entry["jobTypeKey"] for entry in SOLARIS_SUPPLEMENT_JOBS
            ):
                job.update(_solaris_supplement_job(job))
                continue
            table = job.get("uniqueName") or job.get("rewardTable") or ""
            job["rewardTable"] = table
            identity = str(job.get("id") or "").lower()
            explicit = job.get("jobTypePath") or job.get("jobType") or ""
            path = explicit if isinstance(explicit, str) and explicit.startswith("/") else ""
            meta_by_path = _job_meta()
            if not path and region:
                table_name = table.rsplit("/", 1)[-1]
                narmer = None
                if "narmer" in table.casefold():
                    narmer = True
                elif re.fullmatch(r"(?:[a-z]+)?tier[a-z]table[a-c]rewards", table_name, re.I):
                    narmer = False
                matches = []
                for candidate in meta_by_path:
                    tail = candidate.rsplit("/", 1)[-1]
                    suffix = identity[len(tail) :] if identity.startswith(tail) else ""
                    branch_matches = narmer is None or ("/narmer/" in candidate) == narmer
                    if region in candidate and branch_matches and suffix.isdecimal():
                        matches.append(candidate)
                if len(matches) == 1:
                    path = matches[0]
            meta = {}
            if path:
                job["jobTypePath"] = path
                job["jobTypeKey"] = path.rsplit("/", 1)[-1]
                job["isNarmer"] = "/narmer/" in path.casefold()
                meta = _localized_job(path, meta_by_path.get(path.casefold()) or {})
            job["_jobName"] = meta.get("name") or job.get("_jobName") or job.get("type") or ""
            if key == "EntratiSyndicate" and re.search(r"VaultBountyTier[ABC]", table, re.I):
                job["_jobName"] = ""
            job["_jobDesc"] = meta.get("desc") or job.get("_jobDesc") or ""
            job.update(
                _event_identity(
                    "community",
                    path,
                    job.get("language_key") or (f"bounty:{path}" if path else ""),
                    _script_parameters(job),
                )
            )
            job["title_source"] = "client" if meta.get("name") else "community"
            job["desc_source"] = (
                "client" if meta.get("desc") else "community" if job["_jobDesc"] else ""
            )
            # final 来自已匹配官方任务的遭遇战代码，不能从英文名称猜类型。
            job["_jobFinal"] = list(meta.get("final") or job.get("_jobFinal") or [])
        if key == "SolarisSyndicate":
            jobs.extend(
                _solaris_supplement_job(entry)
                for entry in SOLARIS_SUPPLEMENT_JOBS
                if not any(
                    job.get("jobTypeKey") == entry["jobTypeKey"]
                    or re.fullmatch(
                        re.escape(entry["jobTypeKey"]) + r"\d*",
                        str(job.get("id") or ""),
                        re.I,
                    )
                    or re.fullmatch(
                        re.escape(entry["rewardTable"]) + r"[ABC]?",
                        job["rewardTable"].rsplit("/", 1)[-1],
                        re.I,
                    )
                    for job in jobs
                )
            )
            syndicate["jobs"] = jobs
    return result


def _localized_job(path: str, row: dict) -> dict:
    if not path or not i18n.locale_view():
        return row
    english = (_load_file("bounty_jobs_en.json") or {}).get(path.casefold()) or {}
    localized = dict(row)
    for field in ("name", "desc"):
        result = term(f"bounty:{path}", field, official_en=english.get(field) or "")
        if result.resolved_locale:
            localized[field] = result.text
    return localized


def _parse_syndicate_missions(raw: dict) -> list[dict]:
    out = []

    for s in raw.get("SyndicateMissions") or []:
        display = _syndicate_display(s.get("Tag", ""))
        if not display:
            continue
        jobs = []
        for j in s.get("Jobs") or []:
            raw_jt = j.get("jobType", "") or ""
            jt_tail = raw_jt.rsplit("/", 1)[-1]
            # rewards 指向奖励池表（VenusTierETableARewards / NarmerTableARewards ...），
            # 它才是“这一档该用哪个池”的权威依据：Entrati 的 job 顺序与 Tier 并不一致，
            # 100-100 档的 Tier 也与 40-60 档相同，靠位置索引推断必然错位。
            reward_table = (j.get("rewards", "") or "").rsplit("/", 1)[-1]
            _meta = _localized_job(raw_jt, _job_meta().get(raw_jt.lower()) or {})
            jobs.append(
                {
                    **_event_identity(
                        "de", raw_jt, f"bounty:{raw_jt}" if raw_jt else "", _script_parameters(j)
                    ),
                    "title_source": "client" if _meta.get("name") else "asset",
                    "desc_source": "client" if _meta.get("desc") else "",
                    "jobType": _prettify(raw_jt),
                    "jobTypeKey": jt_tail,
                    "jobTypePath": raw_jt,
                    "isNarmer": "/narmer/" in raw_jt.casefold(),
                    "enemyLevels": [j.get("minEnemyLevel"), j.get("maxEnemyLevel")],
                    "standingStages": j.get("xpAmounts") or [],
                    "masteryReq": j.get("masteryReq"),
                    "rewardTable": reward_table,
                    # 任务名表以完整资产路径（小写）为键：Eidolon 的合一众分支与普通
                    # 分支末段同名（都叫 AttritionBountyExt），只按末段查会把两档混为
                    # 一谈。末段回退仅用于兼容旧的短键条目。
                    # 优先用 DE 官方导出重建的 bounty_jobs_zh.json（含中文名 + 描述 +
                    # 末阶段类型），旧表 bounty_job_names.json 只作兜底。
                    "_jobName": (
                        _meta.get("name")
                        or _job_names().get(raw_jt.lower())
                        or _job_names().get(jt_tail, "")
                    ),
                    "_jobDesc": _meta.get("desc") or "",
                    "_jobFinal": _meta.get("final") or [],
                    "_jobStages": _meta.get("stages") or 0,
                }
            )
        # ★ 金星：补上 DE 不下发的「深矿·企业重组（钢铁之路）」档（社区观测，见上方常量注释）
        if s.get("Tag", "") == "SolarisSyndicate":
            jobs.extend(_solaris_supplement_job(x) for x in SOLARIS_SUPPLEMENT_JOBS)
        out.append(
            {
                "id": _oid(s.get("_id")),
                "syndicate": display,
                "syndicateKey": s.get("Tag", ""),
                # 世界种子：DE 每窗口下发，各 Syndicate 同值；小帐篷 A/B/C 的
                # 当前赏金由它 + JobManifest 确定性推算（见 core/tents.py）。
                "seed": s.get("Seed"),
                "activation": _iso_of(s, "Activation"),
                "expiry": _iso_of(s, "Expiry"),
                "jobs": jobs,
            }
        )
    return out


# 沉沦之地（炼狱塔）任务类型代码 -> **wiki `The Descendia` 的本周层名英文**
# （供 `mission_cn()` 二次中文化 / 无键时的英文兜底）。
#
# ★ 2026-09-28 §二：**这张表的英文名原先大面积写错**，而它经 `mission_cn()` 兜底
#   就会变成**错的中文** ⇒ 属「静默错槽」（英文名错 → 中文也错），不是「查不到中文」。
#   实测被卡面暴露的 2 处：`DT_MIMICS` 写 `Exterminate` ⇒ 卡面「歼灭」（应为掠夺轮盘）、
#   `DT_INTERCEPTION` 写 `Interception` ⇒ 卡面「拦截」（应为移动拦截）。
#   依据 = wiki `The Descendia`（2026-09-23，含 Update 44.0）本周 21 层逐层对拍 +
#   `wiki资源-20260928/wiki-表7-Descents-Type.md`；**不是**第三方社区译文（灰机那份已判不可采信）。
#   后 6 条当前无卡面影响（官方键已先命中），一并订正防复发。
DESCENT_TYPES = {
    "DT_ALCHEMY": "Alchemy",
    "DT_BOSS": "Assassination",
    "DT_BREAK_TARGETS": "Destroy Hologlobes",  # 原 Assassination（错）
    "DT_CAPTURE": "Capture",
    "DT_COLLECTION": "Void Flood",  # 原 Recovery（错）
    "DT_DEFENSE": "Defense of a protoframe",  # 原 Defense（错）
    "DT_DEFENSE_PROTECT": "Defense",  # 本轮补齐（手译表原有、代码表缺）
    "DT_EXCAVATION": "Excavation",
    "DT_EXTERMINATE": "Exterminate",
    "DT_INFESTED_SALVAGE": "Infested Salvage",
    "DT_INTERCEPTION": "Mobile Interception",  # 原 Interception（错 ⇒ 卡面「拦截」）
    "DT_LOOT": "Hijack",
    "DT_LOOT_CREATURES": "Gruzzling Plunder",  # 原 Hijack（错）
    "DT_MIMICS": "Plunder Roulette",  # 原 Exterminate（错 ⇒ 卡面「歼灭」）
    "DT_MOVING_INTERCEPTION": "Mobile Interception",  # 本轮补齐
    "DT_NETRACELLS": "Targeted Elimination",  # 原 Recovery（错）
    "DT_PRESURE_GAUGE": "Volatile",  # 原 Excavation（错）
    "DT_PROTOFRAME": "Defense",
    "DT_RACE": "Pursuit",
    "DT_SABOTAGE_DEFENSE": "Defense",  # 原 Sabotage（错 ⇒ 卡面英文）
    "DT_SABOTAGE_HIVE": "Hive",  # 原 Sabotage（错）
    "DT_SHRINE_DEFENSE": "Defense",
    "DT_TIME_TRIAL": "Time Tribulation",  # 本轮补齐
    # ★ 2026-10-11：原写 "Assassination" 是**编造**的（官方无键、wiki 未收录），
    #   卡面会出现英文「Assassination」而注脚又说保留内部代码 ⇒ 两边对不上。
    #   置空：类型列显示内部代码（与注脚「官方无简中、保留内部代码：DT_UNIQUE」一致）。
    "DT_UNIQUE": "",
}


# DE 内部代码 -> 语言表键尾的别名（code 与语言键不同名的少数几个）。
# 用英文描述对上了：EMPBlackHole(Alluring Arcocanids) = Condition_MagneticHounds(迷人弧犬)。
# ★ 2026-10-11：DullBlades（英文 Dull Blades「-50% melee combo chance」）的官方键是
#   `Conquest/PersonalMod_ComboCountChance` = 钝重兵刃（描述「近战连击数几率减少 50%」逐义对上）。
#   ChannelDrain / NoPets 实测官方简中/英文表均无键（DE 占位）⇒ 保留英文，不编。
_CONQUEST_CODE_ALIAS = {"EMPBlackHole": "MagneticHounds", "DullBlades": "ComboCountChance"}


def _conquest_text(raw: str, kind: str) -> tuple[str, str]:
    """科研条目名 -> 官方简中。

    三类条目各有独立前缀，且两条产品线（CT_LAB=深层科研 / CT_HEX=时光科研）
    的「偏差」前缀不同：
      · 偏差 -> ``MissionVariant_{Lab,Hex}Conquest_<X>``
      · 风险 -> ``Condition_<X>``
      · 可选个人减益 -> ``PersonalMod_<X>``
    逐一试前缀，命中即返回 (名称, 描述)。

    ⚠️ DE 的内部代码和语言表键**不是一一对应**：
    ``EMPBlackHole``（英文 Alluring Arcocanids）的语言键其实是
    ``Condition_MagneticHounds``（迷人弧犬）—— 按 code 直查会落空，
    卡面上就会出现「EMP Black Hole：」这种吊着冒号没有说明的行
    （玩家反馈「可选减益没有详细说明」）。所以先过一张代码别名表。
    """
    if not raw:
        return "", ""
    tail = raw.rstrip("/").rsplit("/", 1)[-1]
    tail = _CONQUEST_CODE_ALIAS.get(tail, tail)
    line = "LabConquest" if kind == "CT_LAB" else "HexConquest"
    candidates = (
        f"MissionVariant_{line}_{tail}",
        f"Condition_{tail}",
        f"PersonalMod_{tail}",
        f"MissionVariant_HexConquest_{tail}",
        f"MissionVariant_LabConquest_{tail}",
        tail,
    )
    if i18n.uses_tc_pack():
        official = []
        for base in candidates:
            key = f"/Lotus/Language/Conquest/{base}"
            name = language_term(key)
            if name.resolved_locale:
                official.append((name, language_term(key + "_Desc")))
        if official:
            name, desc = next(
                (pair for pair in official if pair[0].resolved_locale == "tc"), official[0]
            )
            return name.text, desc.text if desc.resolved_locale else ""
        return ui("term.missing"), ""
    for base in candidates:
        key = f"/Lotus/Language/Conquest/{base}"
        name = language_text_zh(key)
        if name:
            return name, language_text_zh(key + "_Desc")
    # 回落：英文语言表 / 美化
    en_name, en_desc = language_text(f"/Lotus/Language/Conquest/MissionVariant_{line}_{tail}")
    if en_name:
        return en_name, en_desc
    en_name, en_desc = language_text(f"/Lotus/Language/Conquest/Condition_{tail}")
    if en_name:
        return en_name, en_desc
    return _prettify(raw), ""


def _parse_archimedea(entry: dict, kind: str) -> dict:
    """深层科研 / 时光科研（Conquests）。

    ⚠️ 数据源踩坑：DE 下发的 ``Conquests`` 里 **CT_LAB 才是深层科研**
    （解剖圣所，敌人 FC_MITW），**CT_HEX 是时光科研**（霍瓦尼亚）。
    旧实现把 ``deepArchimedea`` 接到已废弃的 ``Descents``、把
    ``temporalArchimedea`` 接到 ``Conquests[0]``（其实是 CT_LAB），
    于是两边的任务名、偏差、风险全部张冠李戴。
    """
    if not entry:
        return {}
    missions: list[dict] = []
    risks: list[dict] = []
    seen: set[str] = set()
    for m in entry.get("Missions") or []:
        fac_code = m.get("faction", "")
        diffs = []
        for d in m.get("difficulties") or []:
            tag = (
                ui("archimedea.difficulty_hard")
                if d.get("type") == "CD_HARD"
                else ui("archimedea.difficulty_normal")
            )
            dv_name, dv_desc = _conquest_text(d.get("deviation", ""), kind)
            rk = []
            for r in d.get("risks") or []:
                rn, rd = _conquest_text(r, kind)
                rk.append(rn)
                key = f"{kind}|{r}"
                if key not in seen and (rn or rd):
                    seen.add(key)
                    risks.append({"name": rn, "description": rd})
            diffs.append({"tag": tag, "deviation": dv_name, "deviation_desc": dv_desc, "risks": rk})
        missions.append(
            {
                "missionType": mission_type(m.get("missionType", "")),
                "faction": faction_name(fac_code) if fac_code else "",
                "faction_code": fac_code,
                "difficulties": diffs,
                "expiry": _iso_of(entry, "Expiry"),
            }
        )
    variables = []
    for v in entry.get("Variables") or []:
        vn, vd = _conquest_text(v, kind)
        variables.append({"name": vn, "description": vd})
    return {
        "id": _oid(entry.get("_id")),
        "kind": kind,
        "activation": _iso_of(entry, "Activation"),
        "expiry": _iso_of(entry, "Expiry"),
        "missions": missions,
        "risks": risks,
        "variables": variables,
    }


# ---------------------------------------------------------------------------
# 沉沦之地（炼狱塔）：内部代码 -> 官方简中（★ 2026-09-27 §二）
# ---------------------------------------------------------------------------
# 旧结论「DE 没有给这些代码的官方中文名」是**错的**：`/Lotus/Language/CircleOfHell/`
# 官方有 **268** 键（含 68 个 `CoHChallenge*`），本轮 21 层里 20 层都能查到。
# 之所以以前落英文，是因为**本地 36k 表没收录这个命名空间**，而不是 DE 没给 ——
# 现在 `zh_ext.json` 已覆盖（见 scripts/build_zh_ext.py）。
#
# 解析优先级（对本轮实测的 8 级）：
#   ① 剥 `NC_` 前缀再试（NC_SecuritySpin -> SecuritySpin）
#   ② `CoHChallenge{code}`
#   ③ `CoHChallengeEximus{code}`      ← Eximus 家族（HardShell/PowerHouse/ToxicFire …）
#   ④ `CoHChallenge{code}Only`        ← Manics -> ManicsOnly
#   ⑤ `CoH{code}Desc`                 ← MineField / SecuritySpin / SlipAndSlide
#   ⑥ `CoHProtoframe{code}`           ← Devil / Harrow / Wisp
#   ⑦ 双向子串兜底（归一化：大小写不敏感、去 `-`/`_`/空格；并列歧义 ⇒ 判不可靠）
#   ⑧ 皆无 ⇒ 返回空串，调用方回落英文 + 卡面注脚（**不硬编译名**）
#
# ⚠️ 官方键与内部代码**不是处处一字对应**（`FireChain` 的键是 `CoHChallengeFirechain`、
#    `JumpSmash` 是 `CoHChallengeJumpsmash`、DE 把 `Arbitration` 拼成 `Arbitation`），
#    所以比对一律走归一化；命中后再核语义，**不套近似键**。
_COH_NS = "/Lotus/Language/CircleOfHell"

# 键尾的「族前缀」：归一化后先剥掉再比对，让 `fierytrail` 能对上
# `CoHChallengeFieryTrail`、`escapist` 能对上 `CoHEscapist`。
# 顺序=从长到短（先剥长前缀，避免 `cohchallenge` 被 `coh` 抢先剥掉）。
_COH_FAMILIES = ("cohchallengeeximus", "cohchallenge", "cohprotoframe", "cohgamemode", "coh")


def _norm_key(s: str) -> str:
    """官方键尾 / 内部代码的归一化形：小写 + 去 `-`/`_`/空格。"""
    return re.sub(r"[-_ ]", "", (s or "").lower())


def _coh_stem(tail: str) -> str:
    """键尾去掉族前缀后的「词干」（用于子串兜底）。"""
    n = _norm_key(tail)
    for p in _COH_FAMILIES:
        if n.startswith(p):
            return n[len(p) :]
    return n


@lru_cache(maxsize=1)
def _coh_index() -> dict:
    """用完整的随包 CircleOfHell 索引识别官方键，两种语言共用。"""
    table = _load_file("zh_ext.json") or {}
    out: dict = {}
    for path, val in table.items():
        if not (
            isinstance(path, str)
            and isinstance(val, str)
            and path.startswith(_COH_NS + "/")
            and val
        ):
            continue
        out.setdefault(_norm_key(path[len(_COH_NS) + 1 :]), (path, val))
    return out


def _coh_by_tail(tail: str) -> tuple[str, str]:
    """按归一化键尾取 ``(完整路径, 中文)``；未命中返回 ``("", "")``。"""
    return _coh_index().get(_norm_key(tail), ("", ""))


@lru_cache(maxsize=1024)
def _coh_by_substring(code: str) -> tuple[str, str]:
    """⑦ 双向子串兜底：取**最长交集**且**取值唯一**的键，否则判不可靠返回空。

    例：``FieryTrailRollers`` -> 与 ``CoHChallengeFieryTrail`` 共享 10 个字符、
    与 ``CoHChallengeRollers`` 共享 7 个 ⇒ 取前者（防火道）。
    并列且取值不同时**不猜**（宁可留英文，也不给错名）。
    """
    needle = _norm_key(code)
    if len(needle) < 4:
        return ("", "")
    scored: list[tuple[int, str, str]] = []
    for tail, (path, val) in _coh_index().items():
        stem = _coh_stem(tail)
        if len(stem) < 4:
            continue
        if needle == stem:
            score = 10_000 + len(stem)
        elif needle in stem or stem in needle:
            score = min(len(needle), len(stem))
        else:
            continue
        scored.append((score, path, val))
    if not scored:
        return ("", "")
    scored.sort(key=lambda t: -t[0])
    top = [t for t in scored if t[0] == scored[0][0]]
    if len({t[2] for t in top}) > 1:  # 并列歧义 ⇒ 不猜
        return ("", "")
    return (top[0][1], top[0][2])


# 显式别名：官方键与内部代码**语义同、字面不同**的那几个 —— 算法推不出来，
# 只能人工登记。依据 = 参考卡实机核对过的中文与 CircleOfHell 官方值逐字相等
# ⇒ 由此反查出官方键。**测试会对着官方表复算这一步**（键必须存在、取值必须一致）。
_DESCENT_GOAL_KEY = {
    "BasicBreakTargets": "CoHGamemodeDestroyTargets",  # 摧毁全息球
    "BasicLootCreatures": "CoHCreaturesLoot",  # 贪囤断肢劫掠
    "BasicLoot": "CoHGamemodeCollectionBasic",  # 掠夺
    "BasicMimics": "CoHLootMimicDesc",  # 打开容器
    "BasicRace": "CoHGamemodeRace",  # 时间试炼
    "HeadShotsOnly": "CoHChallengeWeakpointsOnly",  # 只有弱点才会受到伤害
    # 词序被 DE 调换 ⇒ 双向子串够不着（hordeweakpoints vs weakpointhorde），只能登记
    "HordeWeakpoints": "CoHChallengeWeakpointHorde",  # 弱点敌群
    "Escapist": "CoHEscapist",  # 秘密撤离
}

_DESCENT_TYPE_KEY = {
    "DT_INFESTED_SALVAGE": "CoHGamemodePurify",  # 净化
    "DT_CAPTURE": "CoHGamemode99Capture",  # 传承种捕获
    "DT_PRESURE_GAUGE": "CoHGamemodeMeltdown",  # 压力锅
    "DT_SABOTAGE_HIVE": "CoHGamemodeHive",  # 清巢
    "DT_LOOT_CREATURES": "CoHCreaturesLoot",  # 贪囤断肢劫掠
    "DT_SHRINE_DEFENSE": "CoHGamemodeShrineDefense",  # 祈运坛防御
    "DT_MOVING_INTERCEPTION": "CoHGamemodeMobileInterception",  # 移动拦截
    "DT_TIME_TRIAL": "CoHGamemodeRace",  # 时间试炼
    "DT_BREAK_TARGETS": "CoHGamemodeDestroyTargets",  # 摧毁全息球
    "DT_LOOT": "CoHGamemodeLootRoom",  # 掠夺
    "DT_RACE": "CoHGamemodeRace",  # 时间试炼
    # ★ 2026-09-28 §二 本轮新登记的 4 条（算法拼键拼不出：模式名与代码不同字面）
    "DT_SABOTAGE_DEFENSE": "CoHGamemodeDefense",  # 防御（wiki 本周第 4 层 = Defense）
    "DT_INTERCEPTION": "CoHGamemodeMobileInterception",  # 移动拦截（wiki = Mobile Interception）
    "DT_NETRACELLS": "CoHGamemodeKeyTarget",  # 消灭目标（wiki = Targeted Elimination）
    # ⚠️ DT_MIMICS 的官方键**不带 `CoHGamemode` 前缀**（是 `CoHMimicsLoot`）——
    #    这是审计 2026-09-28 新找到的键，正是第 11 层「歼灭」错槽的正解。
    "DT_MIMICS": "CoHMimicsLoot",  # 掠夺轮盘（wiki = Plunder Roulette）
}

# 少数目标的官方键**不在 CircleOfHell 命名空间**（按 code 推不出来）⇒ 登记完整路径。
# ★ `VoidAberration`（2026-09-28 §三）：键在 `Conquest/Condition_*`（科研「风险」族）
#   = **吸血界影**。两重独立来源对得上：字面 = 吸血(Vampyric) + 界影(Liminus)，
#   且 wiki `The Descendia` 本周第 10 层挑战名正是 **Vampyric Liminus**。
#   ⚠ 但仍存疑：官方 Desc 写「双衍王境**界影**」、键落在 `Condition_*`（科研风险）族，
#   不是沉沦之地自己的命名空间 ⇒ **采纳 + 卡面注脚标明来源，待实机确认**。
_DESCENT_GOAL_EXTERNAL = {
    "VoidAberration": "/Lotus/Language/Conquest/Condition_VoidAberration",
}

# 需要卡面注脚提示「来源存疑」的目标代码（见上面 ⚠）。剥 `NC_` 前/后都要覆盖。
DESCENT_GOAL_CAVEAT = frozenset({"VoidAberration", "NC_VoidAberration"})

# 官方**确实没有**键的（实测 CircleOfHell 268 键里查无、wiki 亦未收录）⇒ 卡面留英文 + 注脚。
# ★ 2026-09-28 §二：本轮把 `DT_SABOTAGE_DEFENSE` / `DT_INTERCEPTION` / `DT_NETRACELLS` /
#   `DT_MIMICS` 从下面移出（它们**有官方键**，只是原先没找到）；`DT_BOSS` 也移出
#   （改走官方任务类型表 `missionTypes.json` → `mission_types_zh.json`，`assassination` = 刺杀）。
#   命中数 4 → **1**（只剩 `DT_UNIQUE`）。
DESCENT_TYPE_NO_KEY = frozenset({"DT_UNIQUE"})
# ★ 2026-09-28 §三：目标族原本的 `{VoidAberration, NC_VoidAberration}` 已**清空**
#   （两个代码都接到了官方键 `Conquest/Condition_VoidAberration` = 吸血界影）。
DESCENT_GOAL_NO_KEY: frozenset[str] = frozenset()


def _descent_code_variants(code: str) -> list[str]:
    """① 候选代码：原样 + 剥 ``NC_`` 前缀（顺序即优先级，剥过的那份在后）。"""
    out = [code]
    if code.upper().startswith("NC_") and len(code) > 3:
        out.append(code[3:])
    return out


def _coh_goal(code: str) -> tuple[str, str]:
    """②~⑧：沉沦之地**目标列**（``Challenge`` 代码）-> ``(官方键, 中文)``。"""
    variants = _descent_code_variants(code)
    # ②~⑥ 按模式拼键（归一化精确匹配）
    for base in variants:
        for pat in (
            "CoHProtoframe{0}",
            "CoHChallenge{0}",
            "CoHChallengeEximus{0}",
            "CoHChallenge{0}Only",
            "CoH{0}Desc",
        ):
            hit = _coh_by_tail(pat.format(base))
            if hit[0]:
                return hit
    # 显式别名（推导不出来的语义映射；键名写死，测试断言「键在 + 值等于卡面值」）
    for base in variants:
        alias = _DESCENT_GOAL_KEY.get(base)
        if alias:
            hit = _coh_by_tail(alias)
            if hit[0]:
                return hit
    # 键不在 CircleOfHell 命名空间的少数几个（登记了完整路径，值从运行期词表取）
    for base in variants:
        ext = _DESCENT_GOAL_EXTERNAL.get(base)
        if ext:
            zh = _language_text_for(ext, "zh")
            if zh:
                return (ext, zh)
    # ⑦ 双向子串兜底
    for base in variants:
        hit = _coh_by_substring(base)
        if hit[0]:
            return hit
    return ("", "")


def _coh_type(code: str) -> tuple[str, str]:
    """沉沦之地**任务类型列**（``DT_*``）-> ``(官方键, 中文)``。

    ``DT_*`` 是 DE 的层模式代码，和 CircleOfHell 键同样不是一字对应
    （``DT_INFESTED_SALVAGE`` -> ``CoHGamemodePurify``、``DT_PRESURE_GAUGE``
     -> ``CoHGamemodeMeltdown``），所以**先试按词拼键、再走显式别名表**；
    别名表里的每一项都由测试对着官方表复算。
    """
    if code in DESCENT_TYPE_NO_KEY:
        return ("", "")
    body = code[3:] if code.startswith("DT_") else code
    words = [w for w in body.split("_") if w]
    if words:
        hit = _coh_by_tail("CoHGamemode" + "".join(w.capitalize() for w in words))
        if hit[0]:
            return hit
    alias = _DESCENT_TYPE_KEY.get(code)
    if alias:
        hit = _coh_by_tail(alias)
        if hit[0]:
            return hit
    return ("", "")


_DESCENT_SANCTUARIES_EN = {
    f"{_COH_NS}/CoHProtoframeWisp": "Marie's Sanctuary",
    f"{_COH_NS}/CoHProtoframeHarrow": "Lyon's Sanctuary",
}


def descent_goal_official(code: str) -> tuple[str, str]:
    """沉沦之地目标列：官方键与当前语言的官方值。"""
    if not code or code in DESCENT_GOAL_NO_KEY:
        return ("", "")
    key, zh = _coh_goal(code)
    if i18n.uses_tc_pack() and key:
        return key, language_term(key).text
    if i18n.is_en():
        return key, _language_text_for(key, "en") or _DESCENT_SANCTUARIES_EN.get(key, "")
    return key, zh


def descent_type_official(code: str) -> tuple[str, str]:
    """沉沦之地任务类型列：官方键与当前语言的官方值。"""
    key, zh = _coh_type(code or "")
    if i18n.uses_tc_pack() and key:
        return key, language_term(key).text
    return key, _language_text_for(key, "en") if i18n.is_en() else zh


def descent_goal_zh(code: str) -> str:
    """目标列的当前语言官方名称（缺值时由调用方兜底）。"""
    return descent_goal_official(code)[1]


def descent_type_zh(code: str) -> str:
    """任务类型列的当前语言官方名称（缺值时由调用方兜底）。"""
    return descent_type_official(code)[1]


def _parse_descendia(entries: list[dict], now_ms: int) -> dict:
    """沉沦之地（炼狱塔）：DE ``Descents``，每周一轮、每轮 21 层（DevilTower）。

    每层给 ``Type``（任务类型，DT_*，见 :data:`DESCENT_TYPES`）与 ``Challenge``
    （该层的挑战/复杂化代码）。这两族代码**官方都有简中**（``/Lotus/Language/
    CircleOfHell/``，268 键），由 :func:`descent_type_zh` / :func:`descent_goal_zh`
    按 8 级优先级解析；只有 ``VoidAberration`` 一族与 DT_BOSS / DT_NETRACELLS /
    DT_SABOTAGE_DEFENSE / DT_UNIQUE 实测官方无键，按内部代码原样带出、卡面加注脚。
    """
    cur = _current_entry(entries, now_ms)
    if not cur:
        return {}
    chs = []
    for c in cur.get("Challenges") or []:
        chs.append(
            {
                "index": c.get("Index"),
                "Type": (c.get("Type") or "").strip(),
                "type": DESCENT_TYPES.get(
                    (c.get("Type") or "").strip(), (c.get("Type") or "").strip()
                ),
                "code": (c.get("Challenge") or "").strip(),
            }
        )
    return {
        "activation": _iso_of(cur, "Activation"),
        "expiry": _iso_of(cur, "Expiry"),
        "challenges": chs,
    }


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

# 资产尾段 -> 语言键尾（DE 在键里插/改了词，靠算法推不出来，只能登记）。
_CAL_TAIL_ALIAS = {
    # ResourceDropChance3Day -> ResourceDropChance**Booster**ThreeDay（键里多了 Booster）
    "ResourceDropChance3Day": "ResourceDropChanceBoosterThreeDay",
}
# 可剥的资产后缀（剥掉再试，用于「蓝图」类：OrokinReactorBlueprint -> OrokinReactor）
_CAL_TAIL_STRIP = ("StoreItem", "Blueprint", "Bundle", "Pack")
# 「蓝图」类资产：官方只有基名（无「蓝图」键）时的**合成译名**后缀
_CAL_BLUEPRINT_SUFFIX = "蓝图"
_CAL_BLUEPRINT_MARK = "Blueprint"
# 日历奖励的**合成译名**登记（官方简中无键、但游戏语境有确定官方称谓）。
# · CalendarRivenPack：1999/Items/Bundles 等命名空间 × Name/空/Desc 后缀探测**全空**
#   （2026-09-29 实测）；EN 侧官方名就是「Riven」。U38 更新说明官方中文称其为
#   「裂罅 Mod」（原文「裂罅 Mod——选择后有机会获得以下类型之一」）⇒ 采纳该措辞，
#   走合成注脚自曝（与「蓝图」同机制；沃沃同类卡直接显示「裂罅」，无出处标注）。
_CAL_REWARD_SYNTH = {"CalendarRivenPack": "裂罅 Mod"}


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


def _cal_reward_tails(tail: str) -> list[tuple[str, bool]]:
    """资产尾段 -> 候选语言键尾 ``[(键尾, 是否「蓝图」剥壳)…]``（顺序即优先级）。

    三类变形可叠加（所以按深度递归展开）：
      · ``3Day`` -> ``ThreeDay``（DE 语言键里写全称）
      · 剥资产后缀 ``StoreItem`` / ``Blueprint`` / ``Bundle`` / ``Pack``
      · 词形别名（见 :data:`_CAL_TAIL_ALIAS`；例：剥掉 StoreItem 之后的
        ``ResourceDropChance3Day`` 才对得上键尾 ``ResourceDropChanceBoosterThreeDay``）
    """
    order: list[tuple[str, bool]] = []

    def _push(cand: str, is_bp: bool) -> None:
        if cand and all(c != cand for c, _ in order):
            order.append((cand, is_bp))

    def _expand(cand: str, is_bp: bool, depth: int = 0) -> None:
        _push(cand, is_bp)
        if depth >= 3 or not cand:
            return
        if re.search(r"3Day", cand, re.I):
            _expand(re.sub(r"3Day", "ThreeDay", cand, flags=re.I), is_bp, depth + 1)
        alias = _CAL_TAIL_ALIAS.get(cand)
        if alias:
            _expand(alias, is_bp, depth + 1)
        for suf in _CAL_TAIL_STRIP:
            if cand.endswith(suf) and len(cand) > len(suf):
                _expand(cand[: -len(suf)], is_bp or suf == _CAL_BLUEPRINT_MARK, depth + 1)

    _expand(tail, False)
    return order


def _calendar_reward_name(path: str) -> tuple[str, bool]:
    """日历奖励资产路径 -> ``(中文, 是否合成译名)``。

    主路径：尾段（含 `3Day`→`ThreeDay`、剥 `StoreItem`/`Blueprint`/`Bundle`/`Pack`、
    别名表）× 4 个命名空间 × 3 个后缀，全部拼成**完整路径**查官方简中。

    两个**合成**分支（官方无键，但同族有官方格式范例，注脚会标明）：
      · `…Blueprint` 且只查到基名 ⇒ 基名 + 「蓝图」
        （例：`OrokinReactorBlueprint` 官方只有 `/Lotus/Language/Items/OrokinReactor`
          = 奥罗金反应堆 ⇒ 奥罗金反应堆蓝图）
      · `…FusionBundle` 的官方英文名形如 `6,000 Endo` ⇒ `6000 内融核心`
        （格式照同族官方值 `DuviriCircuitSteelPathSilverFusionBundle` = 4000 内融核心：
          数字裸写、无千分位、无空格）
    """
    if not path:
        return ("", False)
    if cash := _credits_asset(path):
        return cash, False
    if i18n.uses_tc_pack():
        en, _ = language_text(path)
        en_clean = (en or "").strip()
        tail_low = path.rstrip("/").rsplit("/", 1)[-1].lower()
        result = term(path, "name", official_en=en_clean)
        if tail_low == "calendarrivenpack" and result.resolved_locale != i18n.current_lang():
            return language_term(
                "/Lotus/Language/Omega/OmegaGenericMod", official_en="Riven Mod"
            ).text, True
        if m := re.match(r"^([\d,]+)\s+Endo$", en_clean, re.I):
            if tail_low.endswith("fusionbundle"):
                endo = language_term("/Lotus/Language/Game/Marker_FusionBundle").text
                return (f"{m.group(1)} {endo}", True)
        if m := re.match(r"^([\d,]+)\s+Credits?$", en_clean, re.I):
            return (f"{m.group(1)} {ui('baro.credits')}", False)
        if m := re.match(r"^([\d,]+)\s+Kuva$", en_clean, re.I):
            kuva = language_term("/Lotus/Language/Items/Kuva").text
            return (f"{m.group(1)} {kuva}", False)
        return result.text, bool(result.related_source_keys)
    if (
        _STRIP_STORE.sub("", path).casefold()
        == "/lotus/types/recipes/components/formaaurablueprint"
    ):
        # DE 38.5 更新说明直接给出日历奖励的新名字，世界状态沿用旧资产路径。
        return (("Omni Forma Blueprint" if i18n.is_en() else "全能 Forma 蓝图"), False)
    tail = path.rstrip("/").rsplit("/", 1)[-1]
    if not tail:
        return ("", False)
    for cand, is_bp in _cal_reward_tails(tail):
        _key, zh = _card_lang_by_tail(cand)
        if zh:
            zh = _clean_lang_text(zh)
            if is_bp:
                return (zh + (" Blueprint" if i18n.is_en() else _CAL_BLUEPRINT_SUFFIX), True)
            return (zh, False)
        synth = None if i18n.is_en() else _CAL_REWARD_SYNTH.get(cand)
        if synth:
            return (synth, True)
    # 内融核心捆包：官方只给英文 `6,000 Endo`，按同族官方格式合成
    en, _desc = language_text(path)
    m = re.match(r"^\s*([\d,]+)\s+Endo\s*$", en or "", re.I)
    if m and tail.lower().endswith("fusionbundle"):
        if i18n.is_en():
            return (en.strip(), False)  # 官方英文原文即可
        return (f"{int(m.group(1).replace(',', ''))} 内融核心", True)
    return (en or "", False)


def _calendar_upgrade_zh(ref: str) -> str:
    """按覆写的同尾段语言键取当前语言名称。"""
    if not ref:
        return ""
    tail = ref.rstrip("/").rsplit("/", 1)[-1]
    key = "/Lotus/Language/1999/" + tail.removesuffix("Name")
    return language_text_zh(key + "Name") or language_text_zh(key)


def _calendar_upgrade_desc(ref: str) -> str:
    """取日历覆写在当前语言下的同键描述。"""
    if not ref:
        return ""
    tail = ref.rstrip("/").rsplit("/", 1)[-1].removesuffix("Name")
    key = f"/Lotus/Language/1999/{tail}"
    if i18n.uses_tc_pack():
        for suffix in ("Desc", "HUDDesc"):
            result = language_term(key + suffix)
            if result.resolved_locale == "tc":
                return _cal_desc_clean(result.text)
        return ""
    return _cal_desc_clean(language_text_zh(key + "Desc"))


_CAL_UPGRADE_PREFIX = "/Lotus/Upgrades/Calendar/"
_CAL_LANGUAGE_PREFIX = "/Lotus/Language/1999/"


@path_table_index("languages.json", "languages_en.json", "languages_zh.json", "zh_ext.json")
def _calendar_upgrade_refs_by_en(legacy, en, zh, zh_ext) -> dict[str, str]:
    """按官方英文标题反查覆写资产，兼容社区的旧标题和美化资产名。"""
    refs: dict[str, set[str]] = {}
    for ref, entry in (legacy or {}).items():
        if ref.startswith(_CAL_UPGRADE_PREFIX) and isinstance(entry, dict):
            name = entry.get("value")
            if name and not _is_placeholder(name):
                refs.setdefault(name.strip().casefold(), set()).add(ref)
    asset_refs = set(CAL_UPGRADE_CN)
    for table, english in ((en, True), (zh, False), (zh_ext, False)):
        for key, value in (table or {}).items():
            if not (key.startswith(_CAL_LANGUAGE_PREFIX) and key.endswith("Name")):
                continue
            ref = _CAL_UPGRADE_PREFIX + key.removeprefix(_CAL_LANGUAGE_PREFIX).removesuffix("Name")
            asset_refs.add(ref)
            if english and isinstance(value, dict):
                value = value.get("value")
            if english and isinstance(value, str) and value.strip() and not _is_placeholder(value):
                refs.setdefault(value.strip().casefold(), set()).add(ref)
    # 2026-11-11 同一天同一顺序的 DE/社区事件，社区仍下发旧标题及 [PH] 描述。
    refs.setdefault("energy orbs grant shield", set()).add(
        _CAL_UPGRADE_PREFIX + "EnergyOrbsGrantShield"
    )
    asset_names: dict[str, set[str]] = {}
    for ref in asset_refs:
        asset_names.setdefault(_prettify(ref).casefold(), set()).add(ref)
    for name, keys in asset_names.items():
        refs.setdefault(name, keys)
    return {name: next(iter(keys)) for name, keys in refs.items() if len(keys) == 1}


def _calendar_upgrade_event(
    ref: str, name: str = "", desc: str = "", *, source="de", parameters=None
) -> tuple[dict, bool]:
    params = parameters or {}
    key = _CAL_LANGUAGE_PREFIX + ref.rsplit("/", 1)[-1].removesuffix("Name") if ref else ""
    title_key = description_key = ""
    if i18n.uses_tc_pack():

        def resolve(suffixes):
            candidates = [
                (key + suffix, term(key + suffix, "text", parameters=params))
                for suffix in suffixes
                if key
            ]
            return next(
                (
                    (candidate, result.text)
                    for locale in ("tc", "en")
                    for candidate, result in candidates
                    if result.resolved_locale == locale
                ),
                ("", ""),
            )

        title_key, localized = resolve(("Name", ""))
        description_key, localized_desc = resolve(("Desc", "HUDDesc"))
    else:
        localized = _calendar_upgrade_zh(ref)
        localized_desc = _calendar_upgrade_desc(ref)
        if localized:
            title_key = key + "Name" if language_text_zh(key + "Name") else key
        if localized_desc:
            description_key = key + "Desc"
        if not localized and not i18n.is_en():
            localized = CAL_UPGRADE_CN.get(ref, "")
    legacy_name, legacy_desc = language_text(ref)
    source_name = next((v for v in (legacy_name, name) if v and not _is_placeholder(v)), "")
    source_desc = next((v for v in (legacy_desc, desc) if v and not _is_placeholder(v)), "")
    display_name = localized or _clean_lang_text(source_name) or _prettify(ref) or "?"
    description = _cal_desc_clean(_bind_script_text(localized_desc or source_desc, params))
    return (
        {
            "type": "UPGRADE",
            "name": display_name,
            "desc": description,
            "title_source": "client" if localized or legacy_name else source if name else "asset",
            "desc_source": ("client" if localized_desc or legacy_desc else source)
            if description
            else "",
            "description_key": description_key or (key + "Desc" if key else ""),
            **_event_identity(source, ref, title_key or (key + "Name" if key else ""), params),
        },
        not localized and (i18n.uses_tc_pack() or not i18n.is_en() or not source_name),
    )


def _calendar_challenge_event(ref, key, row, source):
    english = (_load_file("challenges_en.json") or {}).get(ref) or {}
    original_name = row.get("title") or english.get("name") or ""
    original_desc = row.get("description") or english.get("desc") or ""
    key = key or _calendar_challenge_key_by_en().get(original_name.strip().casefold(), "")
    params = _script_parameters(row)
    count = row.get("count", english.get("count"))
    if count is None and source == "community":
        match = re.search(r"\d[\d,]*", original_desc)
        if match:
            count = int(match[0].replace(",", ""))
    if count is not None:
        params.setdefault("COUNT", count)
    if not ref and key:
        ref = _calendar_challenge_asset(original_name, params.get("COUNT"))
    desc_key = key.removesuffix("_Name") + "_Description" if key else ""
    name = desc = ""
    if i18n.uses_tc_pack():
        title = term(f"challenge:{ref}", "name", parameters=params) if ref else language_term(key)
        body = (
            term(f"challenge:{ref}", "desc", parameters=params)
            if ref
            else term(desc_key, "text", parameters=params)
            if desc_key
            else None
        )
        if title.resolved_locale:
            name = title.text
        if body and body.resolved_locale:
            desc = body.text
    elif ref:
        meta = _challenge_table().get(ref) or {}
        name, desc = meta.get("name") or "", meta.get("desc") or ""
    elif key and not i18n.is_en():
        name, desc = language_text_zh(key), language_text_zh(desc_key)
    return {
        "type": "CHALLENGE",
        "name": name
        or original_name
        or language_text_zh(ref)
        or language_text(ref)[0]
        or _prettify(ref)
        or "?",
        "desc": desc or original_desc,
        "count": params.get("COUNT"),
        "title_source": "client" if name or english.get("name") else source,
        "desc_source": "client" if desc or english.get("desc") else source if original_desc else "",
        "description_key": desc_key,
        **_event_identity(source, ref, key, params),
    }


@path_table_index("challenges_en.json")
def _calendar_challenge_assets_by_name(table):
    identities = {}
    for path, row in table.items():
        if "/Calendar1999/" in path and row.get("name") and row.get("count") is not None:
            key = row["name"].strip().casefold(), row["count"]
            identities.setdefault(key, []).append(path)
    return identities


def _calendar_challenge_asset(name, count):
    paths = _calendar_challenge_assets_by_name().get((name.strip().casefold(), count)) or []
    return paths[0] if len(paths) == 1 else ""


# 覆写描述里的**纯字母变量槽**（`|CONDITION|` 等）：无官方可填值 ⇒ 按
# 2026-09-24「读顺优先」口径删除（与 `_clean_lang_text` 的 COLOR/数字槽同层清洗；
# 该函数刻意不含纯字母槽以保护 `|COUNT|` 填数链，故这里单独补一层）。
_SOFT_SLOT_RE = re.compile(r"\|[A-Za-z_]{1,24}\|")


def _cal_desc_clean(s: str) -> str:
    """覆写描述上卡清洗：剥标记 → 删纯字母变量槽 → 槽位剥掉后的空格/标点收尾。"""
    s = _clean_lang_text(s)
    s = _SOFT_SLOT_RE.sub("", s)
    s = re.sub(r"\s+([，。；、）%])", r"\1", s)
    # ★ 2026-10-11：剥掉 <DT_RADIATION> 这类标记后，官方原文里紧挨标记的空格会留在
    #   中文之间（「、 5 米范围的 辐射爆炸」「和 电击异常」）。只删「中文/中文标点 与 中文」
    #   之间以及「中文标点 与 数字」之间的空格；「250 伤害」这种数字+单位空格是官方写法，保留。
    s = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", s)
    s = re.sub(r"(?<=[，。；、：（])\s+", "", s)
    return " ".join(s.split())


def _parse_calendar(entry: dict, now_ms: int) -> dict:
    """1999 日历：season 窗口 + 事件表（day N 对应 1999-01-01+(N-1)，与 wfcd 对齐）。

    三类事件的中文都走**官方简中**：
      · CET_CHALLENGE 资产路径 -> (ExportChallenges) -> /Lotus/Language/1999Challenges/*
      · CET_REWARD    资产路径 -> 4 个命名空间 × 尾段变形（见 :func:`_calendar_reward_name`）
      · CET_UPGRADE   资产路径 -> /Lotus/Language/1999/<尾段>Name
        （`/Lotus/Language/1999/` 官方 **716** 键，覆写名都在 —— 旧注释说
          「DE 未在简中导出这些升级名」是错的）
    三类都没有官方键时，卡面留英文 + 注脚（不硬编）。
    """
    if not entry:
        return {}
    days = []
    synthesized: list[str] = []
    no_key: list[str] = []
    for day in entry.get("Days") or []:
        num = day.get("day")
        if num is None:
            continue
        date1999 = datetime(1999, 1, 1, tzinfo=timezone.utc) + timedelta(days=num - 1)
        events = []
        for ev in day.get("events") or []:
            kind = ev.get("type", "")
            if kind == "CET_REWARD":
                ref = ev.get("reward", "")
                name, synth = _calendar_reward_name(ref)
                if not name:
                    name = _prettify(ref)
                    no_key.append(ref.rstrip("/").rsplit("/", 1)[-1])
                elif synth:
                    synthesized.append(name)
                events.append(
                    {"type": "REWARD", "name": name, "ref": ref, **_event_identity("de", ref)}
                )
            elif kind == "CET_CHALLENGE":
                ref = ev.get("challenge", "")
                events.append(
                    _calendar_challenge_event(ref, ev.get("language_key") or "", ev, "de")
                )
            elif kind == "CET_UPGRADE":
                upgrade, fallback = _calendar_upgrade_event(
                    ev.get("upgrade") or "", parameters=_script_parameters(ev)
                )
                if fallback:
                    no_key.append(upgrade["name"])
                events.append(upgrade)
        days.append({"day": num, "date": date1999.date().isoformat(), "events": events})
    return {
        "season": entry.get("Season"),
        "yearIteration": entry.get("YearIteration"),
        "start": _iso_of(entry, "Activation"),
        "expiry": _iso_of(entry, "Expiry"),
        "days": days,
        # 供卡面加注脚：合成译名（官方无键但照同族格式产出）与无键项
        "synthesized": sorted(set(synthesized)),
        "noKey": sorted(set(no_key)),
    }


@path_table_index("languages_en.json")
def _calendar_challenge_key_by_en(table) -> dict[str, str]:
    """日历挑战英文标题（小写）→ ``/Lotus/Language/1999Challenges/*_Name`` 键。

    只给 DE 后备（社区 warframestat）路径用：它的日历只有英文标题、没有资产路径。
    只为 1999Challenges 命名空间建立反查，共用已加载的英文表。
    """
    out: dict[str, str] = {}
    for key, rec in table.items():
        if not (isinstance(key, str) and "/1999Challenges/" in key and key.endswith("_Name")):
            continue
        val = rec.get("value") if isinstance(rec, dict) else rec
        if isinstance(val, str) and val.strip():
            out.setdefault(val.strip().lower(), key)
    return out


_COMMUNITY_CAL_TYPE = {"to do": "CHALLENGE", "big prize!": "REWARD", "override": "UPGRADE"}


def community_calendar(data: dict) -> dict:
    """社区 warframestat 的日历 → 与 :func:`_parse_calendar` 相同的内部结构。

    warframestat 的事件类型是 ``To Do`` / ``Big Prize!`` / ``Override``，名字在
    ``challenge.title`` / ``reward`` / ``upgrade.title`` 里，且不论请求语言都给英文。
    中文模式下挑战按英文标题反查词表。奖励优先按资产路径查词表。
    覆写优先匹配已知资产，标题无法匹配时保留上游可用原文。
    """
    days = []
    synthesized: set[str] = set()
    no_key: set[str] = set()
    has_source_events = False
    for day in data.get("days") or []:
        raw_date = str(day.get("date") or "")[:10]
        try:
            num = datetime.fromisoformat(raw_date).timetuple().tm_yday
        except ValueError:
            num = None
        events = []
        for ev in day.get("events") or []:
            has_source_events = True
            raw_kind = str(ev.get("type") or "").strip().casefold()
            kind = _COMMUNITY_CAL_TYPE.get(raw_kind, raw_kind.removeprefix("cet_").upper())
            if kind not in ("CHALLENGE", "REWARD", "UPGRADE"):
                if ev.get("challenge"):
                    kind = "CHALLENGE"
                elif ev.get("upgrade"):
                    kind = "UPGRADE"
                elif ev.get("reward") or ev.get("uniqueName"):
                    kind = "REWARD"
            if kind == "REWARD":
                reward = str(ev.get("reward") or "")
                ref = str(ev.get("uniqueName") or "")
                if not reward and not ref:
                    continue
                name, synth = _calendar_reward_name(ref)
                if synth:
                    synthesized.add(name)
                events.append(
                    {
                        "type": "REWARD",
                        "name": name or reward or _prettify(ref),
                        "ref": ref,
                        **_event_identity("community", ref),
                    }
                )
            elif kind == "CHALLENGE":
                ch = ev.get("challenge") or {}
                ref = ch.get("asset_id") or ch.get("uniqueName") or ev.get("asset_id") or ""
                if not ref and not (ch.get("title") or ch.get("description")):
                    continue
                key = ch.get("language_key") or ev.get("language_key") or ""
                params = _script_parameters(ev) | _script_parameters(ch)
                events.append(
                    _calendar_challenge_event(ref, key, dict(ch, parameters=params), "community")
                )
            elif kind == "UPGRADE":
                up = ev.get("upgrade") or {}
                name = str(up.get("title") or "")
                desc = str(up.get("description") or "")
                ref = up.get("asset_id") or up.get("uniqueName") or ev.get("asset_id") or ""
                if not ref and not name and not desc:
                    continue
                ref = ref or _calendar_upgrade_refs_by_en().get(name.strip().casefold(), "")
                upgrade, fallback = _calendar_upgrade_event(
                    ref,
                    name,
                    desc,
                    source="community",
                    parameters=_script_parameters(ev) | _script_parameters(up),
                )
                if fallback:
                    no_key.add(upgrade["name"])
                events.append(upgrade)
        days.append({"day": num, "date": raw_date, "events": events})
    if has_source_events and not any(day["events"] for day in days):
        raise ValueError("社区日历的事件类型无法识别")
    season = str(data.get("season") or "")
    if season and not season.startswith("CST_"):
        season = "CST_" + season.upper()
    return {
        "season": season,
        "yearIteration": data.get("yearIteration"),
        "start": data.get("activation"),
        "expiry": data.get("expiry"),
        "days": days,
        "synthesized": sorted(synthesized),
        "noKey": sorted(no_key),
    }


_COMMUNITY_FACTION_CODE = {
    "grineer": "FC_GRINEER",
    "corpus": "FC_CORPUS",
    "infested": "FC_INFESTATION",
    "infestation": "FC_INFESTATION",
    "orokin": "FC_OROKIN",
    "corrupted": "FC_CORRUPTED",
}


def _community_counted(reward: Any) -> list[dict]:
    """社区奖励 countedItems（uniqueName/count）→ DE 形态（ItemType/ItemCount）。"""
    if not isinstance(reward, dict):
        return []
    return [
        {"ItemType": it["uniqueName"], "ItemCount": it.get("count") or 1}
        for it in reward.get("countedItems") or []
        if isinstance(it, dict) and it.get("uniqueName")
    ]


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


def community_goals(
    rows: list, node_fn: Callable[[str], str], now_ms: Optional[int] = None
) -> list[dict]:
    """社区 events 的身份和到期时间与官方 Goals 一一对应。"""
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000) if now_ms is None else now_ms
    goals = []
    for row in rows:
        if not isinstance(row, dict) or not row.get("description") or not _ms(row.get("expiry")):
            raise ValueError("社区活动缺少名称或到期时间")
        end = _ms(row["expiry"])
        grace = _ms(row.get("gracePeriod"))
        last = "gracePeriod" if grace is not None and grace > end else "expiry"
        if not _in_window(row, now_ms, "activation", last):
            continue
        tag = row.get("tag") or ""
        text = _goal_text(
            tag,
            row["description"],
            row.get("tooltip") or "",
            "community",
            _script_parameters(row),
            title_key=row.get("language_key") or "",
            description_key=row.get("description_key") or "",
        )
        if row.get("asset_id"):
            text["asset_id"] = row["asset_id"]
        rewards = []
        reward_facts = {"credits": None, "items": [], "counts": []}
        for reward in row.get("rewards") or []:
            if not isinstance(reward, dict):
                continue
            counted = _community_counted(reward)
            facts = _reward_facts(
                {
                    "countedItems": counted,
                    "credits": reward.get("credits"),
                    "items": [
                        name
                        for name in reward.get("items") or []
                        if isinstance(name, str) and name.startswith("/Lotus/")
                    ],
                }
            )
            for path, count in zip(facts["items"], facts["counts"]):
                name = item_name_opt(path) or _prettify(path)
                rewards.append(f"{name} ×{count}" if count > 1 or counted else name)
            if not facts["items"]:
                rewards.extend(_community_text(item) for item in reward.get("items") or [])
            reward_facts["items"].extend(facts["items"])
            reward_facts["counts"].extend(facts["counts"])
            if facts["credits"]:
                reward_facts["credits"] = (reward_facts["credits"] or 0) + facts["credits"]
        if reward_facts["credits"]:
            rewards.append(credits_text(reward_facts["credits"]))
        maximum = row.get("maximumScore")
        goals.append(
            {
                "tag": row.get("tag") or "",
                "faction": _community_text(row.get("faction") or ""),
                "node": node_fn(row["node"]) if row.get("node") else "",
                "count": row.get("currentScore")
                if isinstance(maximum, (int, float)) and maximum > 0
                else None,
                "goal": maximum if isinstance(maximum, (int, float)) and maximum > 0 else None,
                "expiry": _iso(end),
                "grace": _iso(grace),
                "ended": end <= now_ms,
                "timeLeft": _fmt_left(end - now_ms),
                "_endMs": end,
                "rewards": list(dict.fromkeys(filter(None, rewards))),
                "reward": reward_facts,
                **text,
            }
        )
    return sorted(goals, key=lambda row: (row["ended"], row["_endMs"]))


def community_prime_vault(data: dict, now_ms: Optional[int] = None) -> dict:
    """社区 Varzia 的 ducats/credits 字段对应御品/普通阿耶；常驻未下发。"""
    if str(data.get("character") or "").casefold() != "varzia" or not _ms(data.get("expiry")):
        raise ValueError("社区商人不是有效的 Varzia 轮换")
    inventory = data.get("inventory")
    if not isinstance(inventory, list):
        raise ValueError("社区阿耶货单缺失或格式错误")
    manifest = []
    for row in inventory:
        path, prime, regular = row.get("uniqueName"), row.get("ducats"), row.get("credits")
        if not path or (prime is None and regular is None):
            raise ValueError("社区阿耶商品缺少资产键或价格")
        manifest.append({"ItemType": path, "PrimePrice": prime, "RegularPrice": regular})
    raw = {
        "PrimeVaultTraders": [
            {
                "Activation": data.get("activation"),
                "Expiry": data["expiry"],
                "Manifest": manifest,
                "ScheduleInfo": [
                    {"Expiry": row.get("expiry"), "FeaturedItem": row.get("uniqueName")}
                    for row in data.get("schedule") or []
                ],
            }
        ]
    }
    result = _parse_prime_vault(
        raw, int(datetime.now(timezone.utc).timestamp() * 1000) if now_ms is None else now_ms
    )
    result["evergreen_unavailable"] = True
    return result


def community_clan_rewards(data: dict) -> list[dict]:
    # warframestat 的旧键拼作 rewwards；两种结构都复用 DE 渲染契约。
    rewards = data.get("rewards", data.get("rewwards"))
    if not isinstance(rewards, list) or not data.get("regionUniqueName"):
        raise ValueError("社区氏族奖励缺少区域或奖励表")
    weeks = _parse_clan_rewards(
        {
            "WeeklyVaultBonusRewards": [
                {
                    "WeekCount": data.get("week"),
                    "BonusRegion": data["regionUniqueName"],
                    "Rewards": rewards,
                }
            ]
        },
        0,
    )
    weeks[0]["next_unavailable"] = True
    return weeks


def community_alerts(rows: list, node_fn: Callable[[str], str]) -> list[dict]:
    """社区警报 → :func:`_parse_alerts` 的输出结构（奖励保留路径，由客户端解析物品名）。"""
    raw = []
    for row in rows:
        mission = row.get("mission") or {}
        reward = mission.get("reward") or {}
        raw.append(
            {
                "_id": row.get("id"),
                "Activation": row.get("activation"),
                "Expiry": row.get("expiry"),
                "Tag": row.get("tag"),
                "MissionInfo": {
                    "location": "",
                    "missionType": "",
                    "descText": mission.get("language_key")
                    or mission.get("descText")
                    or _ALERT_KEYS_BY_TITLE.get(
                        str(mission.get("description") or "").strip().casefold(), ""
                    ),
                    "description": mission.get("description"),
                    "asset_id": mission.get("asset_id") or row.get("asset_id"),
                    "parameters": _script_parameters(mission) or _script_parameters(row),
                    "faction": _COMMUNITY_FACTION_CODE.get(
                        str(mission.get("faction") or "").lower(), mission.get("faction", "")
                    ),
                    "minEnemyLevel": mission.get("minEnemyLevel"),
                    "maxEnemyLevel": mission.get("maxEnemyLevel"),
                    "missionReward": {
                        "credits": reward.get("credits"),
                        "countedItems": _community_counted(reward),
                        "items": [
                            p
                            for p in reward.get("items") or []
                            if isinstance(p, str) and p.startswith("/Lotus/")
                        ],
                    },
                },
            }
        )
    out = _parse_alerts({"Alerts": raw, "source": "community"})
    for parsed, row in zip(out, rows):
        mission = row.get("mission") or {}
        parsed["mission"]["node"] = node_fn(mission.get("node", ""))
        mtype = str(mission.get("type") or "")
        parsed["mission"]["type"] = mission_type_zh_by_name(mtype) or mission_type(mtype)
        if i18n.is_en():
            parsed["mission"]["type"] = mtype
        elif i18n.uses_tc_pack():
            parsed["mission"]["type"] = mission_type_display(mtype, official_en=mtype)
        reward = parsed["mission"]["reward"]
        if not reward["items"]:
            names = [
                name
                for name in (mission.get("reward") or {}).get("items") or []
                if isinstance(name, str) and not name.startswith("/")
            ]
            if names:
                reward["item_names"] = [_community_text(name) for name in names]
                reward["item"] = reward["item_names"][0]
    return out


def community_invasions(rows: list, node_fn: Callable[[str], str]) -> list[dict]:
    """社区入侵 → :func:`_parse_invasions` 的输出结构（已完成的不显示，与 DE 路径一致）。"""
    raw = []
    kept = []
    for row in rows:
        if row.get("completed"):
            continue
        attacker = row.get("attacker") or {}
        defender = row.get("defender") or {}

        def code(side: dict) -> str:
            name = str(side.get("factionKey") or side.get("faction") or "")
            return _COMMUNITY_FACTION_CODE.get(name.lower(), name)

        def reward(side: dict) -> dict:
            rw = side.get("reward") or {}
            return {
                "countedItems": _community_counted(rw),
                "credits": rw.get("credits"),
                "items": [
                    p
                    for p in rw.get("items") or []
                    if isinstance(p, str) and p.startswith("/Lotus/")
                ],
            }

        raw.append(
            {
                "_id": row.get("id"),
                "Node": "",
                "LocTag": row.get("language_key") or row.get("locTag") or "",
                "asset_id": row.get("asset_id"),
                "parameters": _script_parameters(row),
                "description": str(row.get("desc") or "")
                if i18n.is_en() or i18n.uses_tc_pack()
                else "",
                "Faction": code(attacker),
                "DefenderFaction": code(defender),
                "DefenderMissionInfo": {"faction": code(defender)},
                "AttackerReward": reward(attacker),
                "DefenderReward": reward(defender),
                "Count": row.get("count"),
                "Goal": row.get("requiredRuns"),
                "completion": row.get("completion"),
                "Activation": row.get("activation"),
                "Expiry": row.get("expiry"),
            }
        )
        kept.append(row)
    out = _parse_invasions({"Invasions": raw, "source": "community"})
    by_id = {str(r.get("id")): r for r in kept}
    for parsed in out:
        row = by_id.get(parsed["id"]) or {}
        parsed["node"] = node_fn(row.get("node", ""))
    return out


def community_daily_deals(rows: list) -> list[dict]:
    """社区每日特惠 → 商品名按 uniqueName 取当前语言官方名（取不到保留社区原名）。"""
    out = []
    for row in rows:
        item = dict(row)
        path = row.get("uniqueName") or ""
        if path:
            item["item"] = item_name_opt(path) or row.get("item", "")
        out.append(item)
    return out


def community_cycle(name: str, data: dict) -> dict:
    """社区 duviri / zariman 周期 → 与 DE 路径同一套状态与派系标签。"""
    out = dict(data)
    state = str(out.get("state") or "")
    if name == "duviri":
        mood = next((m for m in DUVIRI_STATES if m.lower() == state.lower()), state)
        out["state"] = out["spiral"] = mood
        out["stateCn"] = duviri_mood_cn(mood)
    elif name == "zariman":
        low = state.lower()
        if low in _ZARIMAN_STATES:
            out["state"] = low
            out["stateCn"] = "Grineer" if low == "grineer" else "Corpus"
    return out


_COMMUNITY_CONCLAVE_PATTERNS = tuple(
    (re.compile(pattern, re.I), translation)
    for pattern, translation in (
        (r"weekly mission", "每周任务"),
        (r"win (\d+) match(?:es)?(?: of any game type)?", r"赢得 \1 场比赛"),
        (r"complete (\d+) daily challenge[s]?", r"完成 \1 项每日挑战"),
        (r"complete (\d+) match(?:es)?(?: of any game type)?", r"完成 \1 场比赛"),
        (r"capture (\d+) cephalons?", r"捕获 \1 个中枢"),
        (r"return (\d+) cephalons?", r"归还 \1 个中枢"),
        (r"get (\d+) warframe ability kills? in a match", r"单场比赛中使用战甲技能击杀 \1 名敌人"),
        (r"get (\d+) warframe ability kills?", r"使用战甲技能击杀 \1 名敌人"),
        (r"kill (\d+) enem(?:y|ies) with your primary weapon", r"用主武器击杀 \1 名敌人"),
        (r"kill (\d+) enem(?:y|ies) with your secondary weapon", r"用副武器击杀 \1 名敌人"),
        (r"kill (\d+) enem(?:y|ies) with (?:your melee weapon|melee)", r"近战击杀 \1 名敌人"),
        (r"kill (\d+) enem(?:y|ies) with headshots?", r"爆头击杀 \1 名敌人"),
        (r"kill (\d+) enem(?:y|ies) while (?:airborne|in the air)", r"滞空击杀 \1 名敌人"),
        (r"kill (\d+) enem(?:y|ies) while sliding", r"滑行中击杀 \1 名敌人"),
        (r"steal the (?:ball|lunaro) (\d+) times?", r"抢断月动球 \1 次"),
        (r"strike opponents? carrying the ball (\d+) times?", r"冲撞持球对手 \1 次"),
        (r"score (\d+) goals?", r"射门得分 \1 次"),
        (r"pass the (?:ball|lunaro) (\d+) times?", r"传出月动球 \1 次"),
        (r"intercept (\d+) pass(?:es)?(?: from an enemy)?", r"拦截 \1 次传球"),
        (r"catch the (?:ball|lunaro) (\d+) times?", r"接住月动球 \1 次"),
    )
)


def _community_conclave_text(text: str) -> str:
    phrase = text.strip().rstrip(".")
    localized = conclave_text(phrase)
    if localized != phrase:
        return localized
    for pattern, translation in _COMMUNITY_CONCLAVE_PATTERNS:
        match = pattern.fullmatch(phrase)
        if match:
            return match.expand(translation)
    return text


def community_conclave(rows: list) -> list[dict]:
    """社区武形秘仪挑战 → :func:`_parse_conclave` 的输出结构。

    社区只给英文标题 / 描述（无任务资产路径），模式名按英文名反查 DE 模式代码取当前语言名；
    中文匹配词表及已知挑战句式，未知描述保留英文。
    """
    mode_code = {}
    for code, name in PVP_MODE_EN.items():
        mode_code.setdefault(name.lower(), code)
    mode_code["any mode"] = "PVPMODE_ALL"  # 社区把 DE 的「全部模式」叫 Any Mode
    mode_code["none"] = "PVPMODE_NONE"
    out = []
    for row in rows:
        title = str(row.get("title") or "")
        desc = str(row.get("description") or "")
        ref = _conclave_asset_path(row.get("asset_id") or row.get("uniqueName") or title)
        params = _script_parameters(row)
        amount = row.get("amount")
        if amount is not None:
            params.setdefault("ScriptParamValue", amount)
        value = params.get("ScriptParamValue")
        cat = str(row.get("categoryKey") or row.get("category") or "")
        mode = str(row.get("mode") or "")
        code = row.get("modeKey") or mode_code.get(mode.lower(), "")
        text = desc or title
        shown_value = value if value and not re.search(r"\d", text) else None
        key = _conclave_language_key(ref)
        if ref:
            name, _ = language_text(ref)
            if i18n.uses_tc_pack() and key and value is not None:
                text, shown_value = _conclave_tc_challenge(ref, value), None
            elif name:
                text, shown_value = conclave_text(name), value
        if not ref and not i18n.is_en():
            text = _community_conclave_text(text) if not i18n.uses_tc_pack() else text
        out.append(
            {
                "id": _oid(row.get("id")),
                **_event_identity("community", ref, row.get("language_key") or key, params),
                "desc_source": "client" if ref and text != (desc or title) else "community",
                "mode_code": code,
                "mode": (_conclave_tc_mode(code) if i18n.uses_tc_pack() else pvp_mode_name(code))
                if code
                else mode,
                "text": text,
                "value": shown_value,
                "cat": ui("conclave.category_weekly")
                if "week" in cat.lower()
                else ui("conclave.category_daily"),
                "expiry": str(row.get("expiry") or ""),
            }
        )
    out.sort(key=lambda x: (x["cat"] != ui("conclave.category_daily"), x["mode"]))
    return out


def community_flash_sales(rows: list, now_ms: Optional[int] = None) -> list[dict]:
    """社区商城礼包 → :func:`_parse_flash_sales`（同样只收游戏内商店展示的，名称取当前语言官方名）。"""
    raw = [
        {
            "TypeName": row.get("uniqueName") or "",
            "ShowInMarket": bool(row.get("isShownInMarket")),
            "StartDate": row.get("activation"),
            "EndDate": row.get("expiry"),
        }
        for row in rows
    ]
    now = now_ms or int(datetime.now(timezone.utc).timestamp() * 1000)
    return _parse_flash_sales({"FlashSales": raw}, now)


def community_descendia(data: dict, now_ms: Optional[int] = None) -> dict:
    """社区沉沦之地 → 还原成 DE ``Descents`` 条目，复用 :func:`_parse_descendia`。"""
    entry = {
        "Activation": data.get("activation"),
        "Expiry": data.get("expiry"),
        "Challenges": [
            {
                "Index": c.get("index"),
                "Type": str(c.get("typeKey") or "").replace(" ", ""),
                "Challenge": c.get("challengeKey") or "",
            }
            for c in data.get("challenges") or []
        ],
    }
    now = int(time.time() * 1000) if now_ms is None else now_ms
    return _parse_descendia([entry], now)


_COMMUNITY_ARCH_FACTION = {
    "man in the wall": "FC_MITW",
    "the murmur": "FC_MITW",
    "techrot": "FC_TECHROT",
    "scaldra": "FC_SCALDRA",
    "narmer": "FC_NARMER",
    "orokin": "FC_OROKIN",
    "sentient": "FC_SENTIENT",
}


@lru_cache(maxsize=1)
def _mission_code_by_name() -> dict[str, str]:
    en = _load("missionTypes.json") or {}
    out: dict[str, str] = {}
    for code, rec in en.items():
        name = rec.get("value") if isinstance(rec, dict) else rec
        if isinstance(name, str) and name:
            out.setdefault(name.strip().lower(), code)
    return out


def community_archimedeas(rows: list) -> dict[str, dict]:
    """社区 ``archimedeas``（CT_LAB / CT_HEX 列表）→ ``{"deepArchimedea", "temporalArchimedea"}``。

    还原成 DE ``Conquests`` 条目后复用 :func:`_parse_archimedea`：偏差 / 风险 / 个人减益按
    社区给的内部键取当前语言官方名（普通档 = 非硬化风险，硬化档 = 全部风险）。
    """
    kinds = {
        "CT_LAB": "deepArchimedea",
        "CT_HEX": "temporalArchimedea",
        "CT_EXPEDITION": "temporalArchimedea",
    }
    out: dict[str, dict] = {}
    for row in rows:
        kind = str(row.get("typeKey") or row.get("type") or "").replace(" ", "")
        field = kinds.get(kind)
        if not field or field in out:
            continue
        kind = "CT_HEX" if field == "temporalArchimedea" else "CT_LAB"
        missions = []
        for m in row.get("missions") or []:
            fac = str(m.get("factionKey") or m.get("faction") or "")
            mt = str(m.get("missionTypeKey") or m.get("missionType") or "")
            dev = (m.get("deviation") or {}).get("key", "")
            risks = [r for r in m.get("risks") or [] if isinstance(r, dict)]
            missions.append(
                {
                    "faction": _COMMUNITY_ARCH_FACTION.get(
                        fac.lower(), _COMMUNITY_FACTION_CODE.get(fac.lower(), fac)
                    ),
                    "missionType": _mission_code_by_name().get(mt.strip().lower(), mt),
                    "difficulties": [
                        {
                            "type": "CD_NORMAL",
                            "deviation": dev,
                            "risks": [r.get("key", "") for r in risks if not r.get("isHard")],
                        },
                        {
                            "type": "CD_HARD",
                            "deviation": dev,
                            "risks": [r.get("key", "") for r in risks],
                        },
                    ],
                }
            )
        entry = {
            "_id": row.get("id"),
            "Activation": row.get("activation"),
            "Expiry": row.get("expiry"),
            "Type": kind,
            "Missions": missions,
            "Variables": [
                v.get("key", "") for v in row.get("personalModifiers") or [] if isinstance(v, dict)
            ],
        }
        out[field] = _parse_archimedea(entry, kind)
    return out


# ---------------------------------------------------------------------------
# 总入口
# ---------------------------------------------------------------------------


# 各 section 解析失败时的空值（与正常产物同型，下游 `or {}` / `or []` 照常工作）
_SECTION_EMPTY_LIST = frozenset(
    {
        "fissures",
        "dailyDeals",
        "alerts",
        "invasions",
        "news",
        "synthTargets",
        "syndicateMissions",
        "voidStorms",
        "goals",
        "conclaveChallenges",
        "clanRewards",
        "flashSales",
    }
)


# 解析通过 to_thread 执行，失败的 section 记录在线程局部状态。
#   parse_worldstate 把它写进 bundle["_failed"]，取数层据此报「解析失败」，不再拿空值冒充「真没事件」。
_FAILED = threading.local()


def _section(name: str, fn, *args, **kwargs):
    """单个 section 的解析护栏：失败写空值并记日志，**不让整包失败**。

    ★ 2026-10-11（B6）：旧实现任一 section 抛异常（字段形态变化、`$date` 变成 ISO
    串……）⇒ 整个 parse_worldstate 抛 ⇒ 所有日常指令一起报「DE 世界状态返回异常」。
    现在每段独立兜底：坏一段只空一段，其余卡照常出。
    """
    try:
        return fn(*args, **kwargs)
    except Exception as e:  # noqa: BLE001 - 单段失败不得拖垮整包
        from .logging_compat import logger

        logger.warning(f"[sdjk] worldstate section {name} 解析失败，已置空：{e!r}")
        failed = getattr(_FAILED, "names", None)
        if failed is not None:
            failed.append(name)
        if name == "timestamp":
            return ""
        return [] if name in _SECTION_EMPTY_LIST else {}


def parse_worldstate(raw: dict, now_ms: Optional[int] = None) -> dict:
    """DE 原始 worldstate -> 归一化 bundle（键与 warframestat.us 端点同名）。

    每个 section 经 :func:`_section` 独立兜底（失败置空 + 记日志，不整包失败）。
    """
    _FAILED.names = []
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    raw = raw if isinstance(raw, dict) else {}

    def _list(key: str) -> list:
        v = raw.get(key)
        return v if isinstance(v, list) else []

    by_tag: dict[str, list] = {}
    for row in _list("SyndicateMissions"):
        if isinstance(row, dict) and isinstance(tag := row.get("Tag"), str):
            by_tag.setdefault(tag, []).append(row)
    syndicates = {tag: _current_entry(rows, now_ms) for tag, rows in by_tag.items()}
    cetus_end = _ms(syndicates.get("CetusSyndicate", {}).get("Expiry"))
    if cetus_end is None:
        # 旧的赏金板仍可作为平原昼夜的时间锚点；任务与种子仅取当前轮。
        cetus_end = max(
            (
                end
                for row in by_tag.get("CetusSyndicate", [])
                if (end := _ms(row.get("Expiry"))) is not None and end <= now_ms
            ),
            default=None,
        )
    cetus = _section("cetusCycle", cetus_cycle, cetus_end, now_ms)
    zariman = syndicates.get("ZarimanSyndicate") or {}

    def _conquest(kind: str) -> dict:
        entries = (c for c in _list("Conquests") if isinstance(c, dict) and c.get("Type") == kind)
        return _parse_archimedea(_current_entry(entries, now_ms), kind)

    def _sortie(key: str) -> dict:
        entry = _current_entry(_list(key), now_ms)
        return _parse_sortie(entry, archon=key == "LiteSorties") if entry else {}

    def _trader() -> dict:
        visits = [
            r
            for r in _list("VoidTraders")
            if isinstance(r, dict)
            and (start := _ms(r.get("Activation"))) is not None
            and (end := _ms(r.get("Expiry"))) is not None
            and start < end
        ]
        entry = _current_entry(visits, now_ms) or min(
            (r for r in visits if _ms(r["Activation"]) > now_ms),
            key=lambda r: _ms(r["Activation"]),
            default={},
        )
        return _parse_void_trader(entry, now_ms)

    bundle = {
        "timestamp": _section("timestamp", _iso_of, raw, "Time"),
        "cetusCycle": cetus,
        "earthCycle": _section("earthCycle", earth_cycle, cetus),
        "zarimanCycle": _section(
            "zarimanCycle",
            lambda: zariman_cycle(zariman.get("Seed"), _ms(zariman.get("Expiry")), now_ms),
        ),
        "vallisCycle": _section("vallisCycle", vallis_cycle, now_ms),
        "cambionCycle": {
            "state": "fass" if cetus["isDay"] else "vome",
            "expiry": cetus["expiry"],
            "timeLeft": cetus["timeLeft"],
        }
        if cetus
        else {},
        "duviriCycle": _section("duviriCycle", duviri_cycle, now_ms),
        "fissures": _section("fissures", _parse_fissures, raw),
        "sortie": _section("sortie", _sortie, "Sorties"),
        "archonHunt": _section("archonHunt", _sortie, "LiteSorties"),
        "voidTrader": _section("voidTrader", _trader),
        "dailyDeals": _section("dailyDeals", _parse_daily_deals, raw),
        "nightwave": _section("nightwave", _parse_nightwave, raw.get("SeasonInfo") or {}),
        "alerts": _section("alerts", _parse_alerts, raw),
        "invasions": _section("invasions", _parse_invasions, raw, now_ms),
        "news": _section("news", _parse_news, raw),
        "constructionProgress": _section("constructionProgress", _parse_construction, raw, now_ms),
        "synthTargets": _section("synthTargets", _parse_synth, raw),
        "syndicateMissions": _section(
            "syndicateMissions",
            _parse_syndicate_missions,
            {"SyndicateMissions": syndicates.values()},
        ),
        "deepArchimedea": _section("deepArchimedea", _conquest, "CT_LAB"),
        "temporalArchimedea": _section("temporalArchimedea", _conquest, "CT_HEX"),
        "descendia": _section("descendia", _parse_descendia, _list("Descents"), now_ms),
        "calendar": _section(
            "calendar",
            lambda: _parse_calendar(_current_entry(_list("KnownCalendarSeasons"), now_ms), now_ms),
        ),
        "voidStorms": _section("voidStorms", _parse_void_storms, raw, now_ms),
        "goals": _section("goals", _parse_goals, raw, now_ms),
        "conclaveChallenges": _section("conclaveChallenges", _parse_conclave, raw, now_ms),
        "primeVault": _section("primeVault", _parse_prime_vault, raw, now_ms),
        "clanRewards": _section("clanRewards", _parse_clan_rewards, raw, now_ms),
        "flashSales": _section("flashSales", _parse_flash_sales, raw, now_ms),
        "arbitration": None,  # 同上
        "steelPath": None,  # 钢铁之路轮换为外部数据
    }
    failed = set(_FAILED.names)
    if "cetusCycle" in failed:  # 地球 / 魔胎之境由希图斯派生，母段坏了它们也不可信
        failed |= {"earthCycle", "cambionCycle"}
    bundle["_failed"] = sorted(failed)
    return bundle


def next_update_ms(raw: dict, bundle: dict, now_ms: int) -> Optional[int]:
    """原包可继续复用，栏目在最早的开场、结束或换相边界重算。"""
    edges = [
        _ms((bundle.get(key) or {}).get("expiry"))
        for key in ("cetusCycle", "vallisCycle", "duviriCycle")
    ]
    for key in (
        "SyndicateMissions",
        "VoidStorms",
        "Sorties",
        "LiteSorties",
        "Invasions",
        "VoidTraders",
        "Conquests",
        "Descents",
        "KnownCalendarSeasons",
        "Goals",
        "PrimeVaultTraders",
    ):
        rows = raw.get(key)
        if isinstance(rows, list):
            for row in rows:
                if isinstance(row, dict):
                    edges.extend(
                        _ms(row.get(field)) for field in ("Activation", "Expiry", "GracePeriod")
                    )
    return min((v for v in edges if v is not None and v > now_ms), default=None)


def _release_cached_data():
    global _SOL_NODE_INDEX
    _SOL_NODE_INDEX = None
