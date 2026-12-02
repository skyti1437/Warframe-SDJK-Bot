# -*- coding: utf-8 -*-
"""统一的本地物品检索（服务于 wiki 指令）。

为什么需要它
------------
「wiki」原先只查 **warframe.market 物品字典**：那是**可交易品**清单，
Forma、内融核心、赤毒、各种资源都不在里面，于是用户搜这些永远「查无此物」。

本模块把三份本地数据合成一份索引：

===============  ==========  ============================================
来源              条数        覆盖
===============  ==========  ============================================
de_items_zh      17501       DE 官方本地化导出（EN↔CN，最权威）
aliases          1378        玩家黑话 → WM slug（充沛 / 猎人战备 …）
drops            3561        DE 官方掉落表里的物品名（英文为主）
===============  ==========  ============================================

排序规则刻意做成 **精确 > 前缀 > 词边界包含 > 部分词**：
WM 那边的 bug 就是栽在「任意子串」上 —— 搜 ``Forma`` 会命中
``valence_formation``（Valence Formation / 效价炼成），因为 "forma" 是
"formation" 的子串。
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import re
import threading
import time
import zlib
from functools import lru_cache, partial
from itertools import islice
from pathlib import Path
from typing import Optional

try:
    from . import matching  # core 包内正常导入（变体词表同源）
except ImportError:  # 离线脚本把 core/ 当顶层路径导入时
    import matching

try:
    from . import paths as _paths  # 共享只读 JSON 缓存（drops.json 三处读者同一份）
except ImportError:  # 离线脚本把 core/ 当顶层路径导入时
    import paths as _paths

_HERE = Path(__file__).resolve().parent
_DATA = _HERE / "data"
_ALIAS_FILE = _DATA / "aliases.json"
_DE_ITEMS_FILE = _DATA / "de" / "de_items_zh.json"
_CJK = re.compile(r"[一-鿿]")
_DROPS_FILE = _DATA / "drops.json"
_PACKED_INDEX = _DATA / "search_rows.tsv.gz"
_INDEX_FORMAT = "sdjk-search-1"

_NON_WORD = re.compile(r"[^0-9a-z一-鿿]+")

# 官方名里的「族·名」写法（赋能·精确 / 近战·侵染 / 神威·勇武…）。
# 灰机页面名的口径（2026-09-25 浏览器 API 批量实测）：
#   · 武器赋能族 → **保持原序去掉中点**（近战·侵染 → 近战侵染 ✓、神威勇武 ✓）；
#   · 战甲赋能族「赋能·X」→ **交换**成「X赋能」（精确赋能 ✓、保卫者赋能 ✓，
#     而「赋能精确」在灰机是缺失的）。
_FAMILY_NAME = re.compile(r"^([一-鿿]{2})[·・]\s*([一-鿿].*)$")


def _name_variants(name: str) -> list[str]:
    """名字的等价写法：``A·B`` 去中点，并补交换式 ``BA``。

    这样用户按任一写法（游戏内「赋能·精确」/ 中文 wiki 常见的「精确赋能」「侵染近战」/
    无点「近战侵染」）都能在本地索引里命中同一条目。
    ★ 2026-11-10：交换式原先只给「赋能」族；维护者反馈中文 wiki 常把族名挪到后面、与游戏内不一致，
      放开到所有「族·名」（近战 / 主要 / 次要 / 魔导 / 赤毒 / 信条 …）。
    """
    out = [name]
    m = _FAMILY_NAME.match(name or "")
    if m:
        a, b = m.group(1), m.group(2)
        out.append(a + b)
        out.append(b + a)
    return out


def _jload(path: Path) -> dict:
    """读 JSON，文件缺失或损坏时返回空字典（数据文件是可选项）。"""
    if path == _ALIAS_FILE:
        data = _paths.load_json(path)
        return data if isinstance(data, dict) else {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _norm(s: str) -> str:
    """归一化：小写、去标点、压空格。用于比较而非展示。"""
    return _NON_WORD.sub(" ", (s or "").lower()).strip()


_INDEX_LOCK = threading.Lock()


_IndexRow = tuple[str, str, str, str]
_SearchIndex = tuple[tuple[_IndexRow, ...], dict[str, list[int]]]


_FUZZY_CACHE_SIZE = 128


def _batches(source):
    """冷建的大循环按小批交出线程时间，给事件循环调度机会。"""
    source = iter(source)
    deadline = time.monotonic() + 0.003
    while batch := tuple(islice(source, 256)):
        yield from batch
        if time.monotonic() >= deadline:
            time.sleep(0.0002)
            deadline = time.monotonic() + 0.003


def _drop_names() -> tuple[str, ...]:
    """检索只用掉落物名。已有整表时共享，否则取完名字即释放掉率与地点。"""
    table = _paths.load_json(_DROPS_FILE, retain=False)
    return tuple((table.get("items") if isinstance(table, dict) else None) or ())


def _source_paths(data_dir: Path | None = None) -> tuple[Path, ...]:
    files = (
        _DATA / "de" / "name_en.json",
        _DATA / "de" / "name_zh.json",
        _DE_ITEMS_FILE,
        _ALIAS_FILE,
        _DROPS_FILE,
    )
    if data_dir is None or data_dir == _DATA:
        return files
    return tuple(data_dir / path.relative_to(_DATA) for path in files)


def _source_hashes(data_dir: Path | None = None) -> list[str]:
    hashes = []
    for path in _source_paths(data_dir):
        digest = hashlib.sha256()
        with path.open("rb") as source:
            while chunk := source.read(128 * 1024):
                digest.update(chunk)
        hashes.append(digest.hexdigest())
    return hashes


def _packed_rows(path: Path | None = None) -> tuple[_IndexRow, ...] | None:
    """逐行读随包投影，输入变动、缺件或校验失败时交回源表构建。"""
    try:
        with gzip.open(path or _PACKED_INDEX, "rt", encoding="utf-8", newline="") as stream:
            version, count, *hashes = stream.readline().split()
            expected_hashes = _source_hashes() if path is None else _source_hashes(path.parent)
            if version != _INDEX_FORMAT or hashes != expected_hashes:
                return None
            expected = int(count)
            strings = {}
            rows = []
            for key, shown, second, source in _batches(
                csv.reader(stream, delimiter="\t", strict=True)
            ):
                rows.append(
                    (
                        strings.setdefault(key, key),
                        strings.setdefault(shown, shown),
                        strings.setdefault(second, second),
                        strings.setdefault(source, source),
                    )
                )
            return tuple(rows) if rows and len(rows) == expected else None
    except (OSError, EOFError, ValueError, csv.Error, zlib.error):
        return None


def _build_rows() -> tuple[_IndexRow, ...]:
    drops = _drop_names()
    rows: dict[str, _IndexRow] = {}

    def add(first: str, other: str = "", *, source: str) -> None:
        first, other = first or "", other or ""
        first_cn = _CJK.search(first) if first else None
        other_cn = _CJK.search(other) if other and other != first else None
        shown = other if other_cn and not first_cn else first or other
        if first and not first_cn:
            second = first
        else:
            second = other if other != shown or not (first_cn or other_cn) else ""
        for name in (first, other) if other and first != other else (first,):
            if not name:
                continue
            variants = _name_variants(name) if "·" in name or "・" in name else (name,)
            for variant in variants:
                key = _norm(variant)
                if not key:
                    continue
                old = rows.get(key)
                if old is None or ((first_cn or other_cn) and not _CJK.search(old[1])):
                    if key == variant:
                        key = variant
                    rows[key] = (key, shown, second, source)

    # 同路径的官方双语名优先，旧表只补中文名。字典替换保留首个键的位置。
    names_en = _jload(_DATA / "de" / "name_en.json")
    registered = set()
    for path, zh in _batches(_jload(_DATA / "de" / "name_zh.json").items()):
        en = names_en.get(path, "")
        if isinstance(zh, str) and isinstance(en, str):
            add(zh, en, source="官方")
            registered.add(zh)
    del names_en
    for it in _batches(_jload(_DE_ITEMS_FILE).get("items") or ()):
        if isinstance(it, dict) and (zh := it.get("zh")) and zh not in registered:
            add(zh, source="官方")
    del registered
    aliases = _jload(_ALIAS_FILE)
    for section in ("wm_items", "riven_items"):
        for zh, slug in (aliases.get(section) or {}).items():
            add(zh, (slug or "").replace("_", " "), source="别名")
    for en in drops:
        add(en, source="掉落表")

    return tuple(rows.values())


@lru_cache(maxsize=1)
def _build_snapshot():
    indexed_rows = _packed_rows() or _build_rows()
    exact: dict[str, list[int]] = {}
    keys: dict[str, str] = {}
    for index, (key, shown, second, _) in enumerate(_batches(indexed_rows)):
        for name in (shown, second) if second and second != shown else (shown,):
            normalized = keys.get(name)
            if normalized is None:
                normalized = matching.normalize_name(name)
                if normalized == name:
                    normalized = name
                elif normalized == key:
                    normalized = key
                keys[name] = normalized
            if normalized:
                hits = exact.get(normalized)
                if hits is None:
                    exact[normalized] = [index]
                elif hits[-1] != index:
                    hits.append(index)
    # 每代独享模糊结果；在途旧查询只会写回它自己那一代。
    rank = lru_cache(maxsize=_FUZZY_CACHE_SIZE)(partial(_rank_rows, indexed_rows))
    return (indexed_rows, exact), rank


def _build_index() -> _SearchIndex:
    return _get_snapshot()[0]


def _get_snapshot():
    with _INDEX_LOCK:
        return _build_snapshot()


def _get_index() -> _SearchIndex:
    return _build_index()


def _index() -> tuple[_IndexRow, ...]:
    return _get_index()[0]


def _clear_index() -> None:
    with _INDEX_LOCK:
        _build_snapshot.cache_clear()


_index.cache_clear = _build_index.cache_clear = _clear_index
_index.cache_info = _build_index.cache_info = _build_snapshot.cache_info
_index.cache_parameters = _build_index.cache_parameters = _build_snapshot.cache_parameters


def _score_patterns(query: str) -> tuple[re.Pattern, Optional[re.Pattern]]:
    whole = re.compile(rf"(?<![0-9a-z]){re.escape(query)}(?![0-9a-z])")
    # 单词查询已被 whole 覆盖。多词查询的任意部分词仍需满足词边界。
    parts = "|".join(re.escape(part) for part in query.split() if len(part) >= 2 and part != query)
    partial = re.compile(rf"(?<![0-9a-z])(?:{parts})(?![0-9a-z])") if parts else None
    return whole, partial


def _score(
    query: str, key: str, patterns: Optional[tuple[re.Pattern, Optional[re.Pattern]]] = None
) -> int:
    """匹配分档。0 精确 / 1 前缀 / 2 词边界包含 / 3 部分词命中 / -1 不匹配。"""
    if key == query:
        return 0
    if key.startswith(query):
        return 1
    whole, partial = patterns if patterns is not None else _score_patterns(query)
    if query in key and whole.search(key):
        return 2
    if partial is not None and partial.search(key):
        return 3
    return -1


def _tc_exact_search(query: str, limit: int) -> list[dict]:
    from .game_terms import tc_name_matches, tc_query_english

    if hits := dict.fromkeys((tc, en) for _, tc, en in tc_name_matches(query)):
        return [
            {"name": tc, "en": en, "source": "官方", "score": 0}
            for tc, en in list(hits)[: max(1, limit)]
        ]
    if (english := tc_query_english(query)) != query:
        return [{"name": query.strip(), "en": english, "source": "别名", "score": 0}]
    return []


def search(query: str, limit: int = 8) -> list[dict]:
    """在本地索引里检索物品。

    Args:
        query: 用户输入（中文名 / 英文名 / 黑话均可）。
        limit: 最多返回几条。

    Returns:
        ``[{"name", "en", "source", "score"}]``，按相关度升序。
    """
    q = _norm(query)
    if len(q) < 1:
        return []
    if names := matching.riven_tc_ids(query):
        if len(names) != 1:
            return []
        en = names[0]
        return [{"name": matching.riven_tc_names()[en], "en": en, "source": "官方", "score": 0}]
    tc_hits = []
    if __package__ and _CJK.search(query):
        from . import i18n

        tc_hits = _tc_exact_search(query, limit)
        if tc_hits and i18n.uses_tc_pack():
            return tc_hits
    # ★ C1（2026-10-03）：先做一次**归一化精确**（matching.normalize_name：
    #   大小写/空格/中点/全半角无关）——「阿索代prime」≡「阿索代 Prime」。
    #   命中直接返回，不动下方原有打分链（零回归）。
    nq = matching.normalize_name(query)
    (rows, exact), rank = _get_snapshot()
    if hits := exact.get(nq):
        # 与评分分支一样，已命中时 limit <= 0 仍保留首条。
        return [
            {"name": rows[i][1], "en": rows[i][2], "source": rows[i][3], "score": 0}
            for i in hits[: max(1, limit)]
        ]
    if tc_hits:
        return tc_hits
    limit = max(1, limit)
    # 长查询和全量导出只做当次计算，缓存只保留小页的行号。
    hits = rank(q, limit) if len(q) <= 128 and limit <= 32 else _rank_rows(rows, q, limit)
    return [
        {"name": rows[i][1], "en": rows[i][2], "source": rows[i][3], "score": score}
        for score, i in hits
    ]


def _rank_rows(rows, q, limit):
    patterns = _score_patterns(q)
    scored = []
    for i, (key, shown, _, _) in enumerate(rows):
        score = _score(q, key, patterns)
        if score >= 0:
            scored.append((score, len(key), shown, i))
    scored.sort()
    seen = set()
    hits = []
    for score, _, shown, i in scored:
        name = shown.lower()
        if name not in seen:
            seen.add(name)
            hits.append((score, i))
            if len(hits) >= limit:
                break
    return tuple(hits)


def best(query: str) -> Optional[dict]:
    """返回最相关的一条，无结果时返回 ``None``。"""
    hits = search(query, limit=1)
    return hits[0] if hits else None


# WM 展示名里的中文后缀（「Banshee Prime 一套」这类）
_ZH_SUFFIXES = (" 一套", " 蓝图", " 机体", " 系统", " 头部神经光元", " 头部", " 配件")


@lru_cache(maxsize=1)
def _alias_slug_index() -> dict[str, str]:
    """别名键（归一化）→ slug；wm_items 优先于 riven_items。

    别名条目的展示名可能是英文缩写（DJ / AMP / octavia），此时 ``en`` 字段
    拿不到 slug，只能回别名词典按归一化键反查（2026-09-24 实测）。
    """
    out: dict[str, str] = {}
    aliases = _jload(_ALIAS_FILE)
    for sec in ("riven_items", "wm_items"):  # wm 后写 → wm 覆盖
        for key, slug in (aliases.get(sec) or {}).items():
            if key and slug:
                out[_norm(key)] = slug
    return out


def _official_zh_by_en() -> dict[str, str]:
    """归一化英文显示名 → DE 官方简中名（只含已翻译条目）。

    数据由 ``scripts/build_name_en_zh.py`` 从 DE 官方双语词表
    （dict.en.json / dict.zh.json，35,865 条同键）交集生成。
    """
    return _paths.table_section(_paths.load_table("de/name_en_zh.json"), "names")


def _title_en(name: str) -> str:
    """小写英文转写 → 国际服英文原名写法（逐词首字母大写）。"""
    return " ".join(w[:1].upper() + w[1:] for w in (name or "").split())


def base_slug(slug: str) -> str:
    """剥套装/变体前后缀 → 基体 slug（``nekros_prime_set`` → ``nekros``）。

    变体词表复用 ``core.matching``（赤毒/信条/亡魂/破坏者/棱晶/圣洁/终幕/
    MK1…中英同表），保证与紫卡/倾向路径同一口径。按**下划线词边界**剥，
    保留词形（``arcane_energize`` 不能被归一化成 ``arcaneenergize``）；
    剥空了就原样返回。
    """
    s = str(slug or "").strip().lower()
    for suf in ("_set", "_blueprint"):
        if s.endswith(suf) and len(s) > len(suf):
            s = s[: -len(suf)]
    parts = [p for p in s.split("_") if p]
    while parts and matching.strip_variant_norm(parts[0]) == "":
        parts.pop(0)  # 词头变体：kuva_ / prisma_ / mk1_ …
    while parts and matching.strip_variant_norm(parts[-1]) == "":
        parts.pop()  # 词尾变体：_prime / _wraith / _vandal …
    return "_".join(parts) or s


def wiki_title(name: str) -> str:
    """灰机 wiki 页面标题归一（2026-09-25 浏览器 API 实测，API 批量核对）。

    含中文的名字**去掉空格与中点**：``玻之武杖 Prime`` → ``玻之武杖Prime``
    （带空格就是「本页面不存在」）、``赤毒·布拉玛`` → ``赤毒布拉玛``、
    ``猎人 战备`` → ``猎人战备``、``Mesa 的华尔兹`` → ``Mesa的华尔兹``；
    **纯拉丁名保持原样**（``Nekros Prime`` / ``Excalibur Umbra`` 页面就带空格，
    去掉反而 404）；连字符不动（``MK1-布莱顿`` 是页面名）。

    ★ 战甲赋能族例外：``赋能·精确`` 在灰机是 **``精确赋能``**（交换式，
    ``赋能精确`` 反而缺失）；而武器赋能族（近战·/次要·/主要·/神威·/瀑流·/
    双枪·…）是**保持原序去中点**（``近战侵染`` ✓）——两条都经 API 实测。
    """
    if not name or not _CJK.search(name):
        return name
    m = re.match(r"^赋能[·・]\s*(.+)$", name)
    if m:
        return f"{m.group(1)}赋能"
    return re.sub(r"[\s\u3000·・]+", "", name)


def page_name_from_slug(slug: str) -> str:
    """WM slug → wiki 页面名（**国际服口径**）。

    ``nekros_prime_set`` → ``Nekros Prime``（DE 简中不翻译战甲名，直接用英文）；
    ``torid`` → ``托里德``；``fleeting_expertise`` → ``弹指瞬技``。
    先剥 ``_set`` / ``_blueprint``（套装/蓝图页与本体同页），再查官方对照表，
    表里没有（= 未翻译）就用英文原名。
    """
    s = str(slug or "").strip().lower()
    if not s:
        return ""
    cands: list[str] = []
    for suf in ("_set", "_blueprint"):
        if s.endswith(suf) and len(s) > len(suf):
            cands.append(s[: -len(suf)])
    cands.append(s)
    table = _official_zh_by_en()
    for c in cands:
        en = _title_en(c.replace("_", " "))
        zh = table.get(_norm(en))
        if zh:
            return zh
    return _title_en(cands[0].replace("_", " "))


def wiki_page_name(hit: dict, base: bool = False) -> str:
    """检索命中 → 灰机 wiki 页面名（**国际服口径**）。

    DE 官方简中**不翻译战甲名**（Nekros / Banshee / Volt 直接用英文），
    只翻译武器 / MOD / 赋能等（Torid → 托里德、Fleeting Expertise →
    弹指瞬技）；国服旧译（御魂主宰 / 恸哭女妖）与社区黑话拼进
    ``/wiki/<名>`` 都是死链（2026-09-24 用户实测：搜「摸尸」给出
    「御魂主宰」，wiki 无此页）。所以：

    1. 别名命中 → 按 slug 落官方名（未翻译即英文原名）；
    2. 官方 / 掉落表命中 → 英文名查官方对照表；
    3. WM 展示名剥掉「一套 / 蓝图」等后缀再试；
    4. 都查不到时原样回落，绝不返回空串。

    Args:
        base: 查询**没有**指明变体（p/prime/亡魂…）时置 True —— 页面名落到
            基体（``nekros_prime_set`` → ``Nekros``），变体由调用方另列
            （2026-09-24 用户口径：没指明就只介绍基础的）。
    """
    name = (hit or {}).get("name") or ""
    if not name:
        return name
    # 1) 别名表反查 slug（黑话 / 中文名 → 官方名；任何来源都先试，
    #    官方条目里也有 en 字段是内部名（如 rifle）的脏行，不能先信 en）
    slug = _alias_slug_index().get(_norm(name))
    if slug:
        return page_name_from_slug(base_slug(slug) if base else slug)
    # 2) 别名条目但反查不到：en 是 slug 转写形态（banshee prime set）
    if (hit or {}).get("source") == "别名":
        en = (hit.get("en") or "").strip()
        if en and not _CJK.search(en):
            s = en.replace(" ", "_")
            return page_name_from_slug(base_slug(s) if base else s)
        return name
    # 3) 官方条目：展示名本身就是 DE 官方简中名
    if (hit or {}).get("source") == "官方":
        return name
    # 4) 英文名（掉落表 / WM 展示名）：剥中文后缀 → 查官方对照表
    table = _official_zh_by_en()
    cand = name
    for suf in _ZH_SUFFIXES:
        if cand.endswith(suf):
            cand = cand[: -len(suf)]
    for c in (cand, hit.get("en") or ""):
        if not c:
            continue
        for s in (c, re.sub(r"(?i)\s+(blueprint|set)$", "", c)):
            zh = table.get(_norm(s))
            if zh:
                return zh
    return cand or name
