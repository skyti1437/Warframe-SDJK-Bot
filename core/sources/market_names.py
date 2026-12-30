"""Warframe Market 的名称匹配、物品目录与紫卡词典索引。"""

from __future__ import annotations

import re
from contextlib import contextmanager
from contextvars import ContextVar
from sys import float_info
from types import MappingProxyType
from typing import Optional

from .. import i18n, matching


def norm_wm_name(s: str) -> str:
    """WM 物品名的匹配归一化：去空白、小写、抹掉**独立成词**的 Prime 字样。

    「Saryn Prime 蓝图」与用户输入「Saryn蓝图」归一化后同为「saryn蓝图」。

    ★ 2026-09-20 修：以前是 ``.replace("prime", "")`` 的**子串**替换，副作用有两个：
      · 英文「Primed Smite Grineer」被切成「dsmitegrineer」（Primed 里的 prime 被吃掉）；
      · 用户输入「毁灭Gprime」被切成「毁灭g」——**Prime 语义在归一化里凭空消失**，
        于是「毁灭Gprime」反而匹配到**非 Prime** 的 smite_grineer（价格/订单全不对）。
    现在只在 prime 后面**不紧跟 ASCII 字母**时才抹（词尾、后接中文都算独立出现），
    「primed」这类单词因此保持完整。
    """
    t = re.sub(r"\s+", "", (s or "").lower())
    return re.sub(r"prime(?![a-z])", "", t)


# 部件词 -> WM slug 英文词（长词在前，避免「神经光元」被「头部神经光元」截胡）
COMPONENT_WORDS: list[tuple[str, str]] = [
    ("头部神经光元", "neuroptics"),
    ("神经光元", "neuroptics"),
    ("蓝图", "blueprint"),
    ("机体", "chassis"),
    ("系统", "systems"),
    ("头盔", "helmet"),
    ("枪管", "barrel"),
    ("枪机", "receiver"),
    ("枪托", "stock"),
    ("枪膛", "barrel"),
    ("刀刃", "blade"),
    ("护手", "guard"),
    ("刃", "blade"),
    ("握柄", "hilt"),
    ("握把", "grip"),
    ("剑柄", "hilt"),
    ("弓弦", "string"),
    ("弓臂", "limb"),
    ("连结部", "link"),
    ("卷线器", "coil"),
    ("星体", "orbiter"),
]


def split_component_query(query: str) -> Optional[tuple[str, str, str]]:
    """把「席瓦蓝图」拆成 (基名「席瓦」, 部件词「蓝图」, 部件英文词 blueprint)。

    不是「基名+部件词」结构返回 None。
    """
    q = query.strip()
    for cn, en in COMPONENT_WORDS:
        if q.endswith(cn) and len(q) > len(cn):
            return q[: -len(cn)].strip(), cn, en
    return None


def match_wm_normalized(query: str, items: list[dict]) -> Optional[dict]:
    """按归一化名称匹配 WM 物品（精确 -> 包含，包含时整套优先）。

    Returns:
        命中的物品 dict；归一化后为空或无命中返回 None。
    """
    qn = norm_wm_name(query)
    if not qn:
        return None
    # 归一化会抹掉 Prime，于是「毁灭 Grineer」与「毁灭 Grineer Prime」会塌成同一个
    # 字符串 —— 精确分支和包含分支都可能同时命中两者。统一按**输入里有没有写 Prime**
    # 裁决：写了就选 Prime 版，没写就选普通版。
    want_prime = "prime" in re.sub(r"\s+", "", (query or "").lower())

    def _score(it: dict) -> int:
        tags = set(it.get("tags") or [])
        if "set" in tags:
            return 0
        if not ({"component", "blueprint"} & tags):
            return 1
        return 2

    def _prefer(cands: list[dict]) -> list[dict]:
        if len(cands) <= 1:
            return cands
        if want_prime:
            primed = [it for it in cands if "prime" in (it.get("url_name") or "")]
            if primed:
                return primed
        else:
            plain = [it for it in cands if "prime" not in (it.get("url_name") or "")]
            if plain:
                return plain
        return cands

    exact = [it for it in items if norm_wm_name(it.get("zh")) == qn]
    if exact:
        return min(_prefer(exact), key=_score)
    exact_en = [it for it in items if it.get("en") and norm_wm_name(it.get("en")) == qn]
    if exact_en:
        return min(_prefer(exact_en), key=_score)

    def _contains_ok(name: str) -> bool:
        """包含匹配的护栏（2026-10-05）：只认「**前缀**」或「近似整名」。

        ★ 中段子串会静默劫持：实测 `wm Garap` 的 `garap` 是
          `akjagaraprimeset`（Akjagara Prime Set）的中段子串 ⇒ 被配到
          akjagara_prime_set；真值是 gara_prime_set（`garap` 是它的前缀）。
        「近似整名」保留「只写名字后半段」的查询（如 `wm 膛室 → 分裂膛室`）。
        """
        n = norm_wm_name(name)
        if not n or qn not in n:
            return False
        return n.startswith(qn) or len(qn) >= len(n) - 4

    contains = [
        it
        for it in items
        if _contains_ok(it.get("zh")) or (it.get("en") and _contains_ok(it.get("en")))
    ]
    if not contains:
        return None
    return min(_prefer(contains), key=_score)


class _MarketRow(dict):
    """归一化表供多个查询共享；保留 dict 读取和 JSON 序列化契约。"""

    def _readonly(self, *args, **kwargs):
        raise TypeError("市场快照只读")

    __setitem__ = __delitem__ = __ior__ = clear = pop = popitem = setdefault = update = _readonly


def _valid_wm_names(row) -> bool:
    names = row.get("i18n")
    if names is not None and not isinstance(names, dict):
        return False
    for lang in ("zh-hans", "en"):
        entry = (names or {}).get(lang)
        if entry is not None and (
            not isinstance(entry, dict)
            or (entry.get("name") is not None and not isinstance(entry["name"], str))
        ):
            return False
    return True


def _valid_optional_stat(value) -> bool:
    return value is None or (type(value) in (int, float) and 0 <= value <= float_info.max)


def _valid_wm_item(row) -> bool:
    if not isinstance(row, dict) or not all(
        isinstance(row.get(key), str) and row[key].strip() for key in ("id", "slug")
    ):
        return False
    tags = row.get("tags")
    return (
        _valid_wm_names(row)
        and (tags is None or isinstance(tags, list) and all(isinstance(tag, str) for tag in tags))
        and (row.get("gameRef") is None or isinstance(row["gameRef"], str))
        and (row.get("tradable") is None or isinstance(row["tradable"], bool))
        and all(
            row.get(k) is None or type(row[k]) is int for k in ("maxRank", "ducats", "tradingTax")
        )
    )


def _wm_item_rows(raw):
    """逐行归一化供快照构建，避免同时保留两份完整的物品行。"""
    for it in raw if isinstance(raw, list) else ():
        if not _valid_wm_item(it):
            continue
        translations = it.get("i18n") or {}
        names = {
            code: name
            for code, value in translations.items()
            if isinstance(value, dict) and isinstance(name := value.get("name"), str) and name
        }
        yield {
            "id": it["id"],
            "url_name": it["slug"],
            "game_ref": it.get("gameRef") or "",
            "zh": names.get("zh-hans", ""),
            "en": names.get("en", ""),
            "names": MappingProxyType(names),
            "ducats": it.get("ducats"),
            "trading_tax": it.get("tradingTax"),
            "tradable": it.get("tradable"),
            "tags": tuple(it.get("tags") or ()),
            # ★ 2026-09-25：WM 自带 maxRank（赋能 5 / 川流不息 5 / 生命力 10）——
            #   「满级」筛选过去写死 10，赋能与一批 5 级 MOD 必然查空。
            "max_rank": it.get("maxRank"),
        }


class _WMItems(tuple):
    def __new__(cls, rows):
        return super().__new__(cls, map(_MarketRow, rows))

    def __init__(self, rows):
        # 精确匹配保留首个同名项，套装的 ID 反查沿用最后一项。
        self.by_id = MappingProxyType({row.get("id"): row for row in self})
        self.by_slug = MappingProxyType(
            {(row["url_name"] or "").lower(): row for row in reversed(self)}
        )
        self.by_zh = MappingProxyType(
            {(row["zh"] or "").strip().casefold(): row for row in reversed(self)}
        )
        self.by_en = MappingProxyType(
            {(row["en"] or "").strip().lower(): row for row in reversed(self)}
        )
        self.families = matching.family_prefixes(row["zh"] or "" for row in self)


_RIVEN_QUERY_TABLES = ContextVar("riven_query_tables", default=None)


@contextmanager
def riven_query_tables():
    """同一次市场查询的解析、建议与家族回退使用同一版武器表。"""
    token = _RIVEN_QUERY_TABLES.set({})
    try:
        yield
    finally:
        _RIVEN_QUERY_TABLES.reset(token)


class _RivenWeapons(tuple):
    def __new__(cls, rows, own_slugs):
        return super().__new__(cls, map(_MarketRow, rows))

    def __init__(self, rows, own_slugs):
        self.own_slugs = frozenset(own_slugs)
        self._index = None
        self._listed = {}

    def listed_family(self, key, index):
        if self._index is not index:
            listed = {}
            for row in self:
                if row["url_name"] in self.own_slugs:
                    family = matching.family_key(row["en"], index)
                    listed.setdefault(family, []).append(row)
            self._listed, self._index = listed, index
        return self._listed.get(key, ())


def _wm_by_slug(items, slug):
    if isinstance(items, _WMItems):
        return items.by_slug.get(slug.lower())
    return next((row for row in items if row.get("url_name") == slug), None)


def _tc_wm_display(item):
    """由 WM gameRef 绑定 DE 物品，原样保留 slug、英文密语名称与部件数据。"""
    if item is None or not i18n.uses_tc_pack():
        return item
    from ..game_terms import term

    ref = item.get("game_ref")
    display = (
        term(f"asset:{ref}", "name", official_en=item.get("en") or "").display()
        if isinstance(ref, str) and ref.lower().startswith("/lotus/")
        else item.get("en") or i18n.format_ui("term.missing")
    )
    return {**item, "names": {**(item.get("names") or {}), "zh-hant": display}}


def _match_wm_display_name(query, items):
    official = match_official_name(query, items)
    tc_display = i18n.uses_tc_pack()
    if official and not tc_display:
        return official
    if not query.isascii() and i18n.locale_view("tc"):
        from ..game_terms import tc_name_matches, tc_query_english, term

        refs = {path for path, _, _ in tc_name_matches(query)}
        matches = {}
        for item in items:
            ref = item.get("game_ref")
            if not isinstance(ref, str) or not ref.lower().startswith("/lotus/"):
                continue
            if ref.casefold() in refs:
                matches[item["url_name"]] = item
            elif tc_display and not refs:
                name = term(f"asset:{ref}", "name")
                if name.resolved_locale == "tc" and name.text.casefold() == query.casefold():
                    matches[item["url_name"]] = item
        if len(matches) == 1:
            return next(iter(matches.values()))
        if (english := tc_query_english(query)) != query:
            hit = match_official_name(english, items) or match_official_name(
                f"{english} Set", items
            )
            if hit:
                return hit
    return official


def match_official_name(query: str, items: list[dict]) -> Optional[dict]:
    """按**官方名**精确匹配：官方简中 > 官方英文 > WM slug。

    ★ 2026-09-20 加。WM 物品表自带的官方简中（`i18n.zh-hans.name`）是唯一权威，
    必须排在别名词典（黑话）**之前**：词典里存在「官方名指向别的物品」的错误映射
    （如 `'压迫点' -> serration` —— 「压迫点」其实是 Pressure Point，
    而 serration 是「膛线」），以前词典优先，用户照官方名输入会拿到完全不相关的东西。

    用 casefold 比较，因此「压迫点 prime」也能精确命中官方名「压迫点 Prime」。
    """
    q = (query or "").strip()
    if not q:
        return None
    qf = q.casefold()
    if isinstance(items, _WMItems):
        return (
            items.by_zh.get(qf)
            or items.by_en.get(q.lower())
            or items.by_slug.get(q.lower().replace(" ", "_"))
        )
    for it in items:
        if (it.get("zh") or "").strip().casefold() == qf:
            return it
    low = q.lower()
    for it in items:
        if (it.get("en") or "").strip().lower() == low:
            return it
    slug = low.replace(" ", "_")
    for it in items:
        if (it.get("url_name") or "").lower() == slug:
            return it
    return None
