"""Warframe Market 物品、玄骸武器与紫卡别名解析。"""

from __future__ import annotations

import asyncio
import difflib
import json
import re
from typing import Optional

from .. import i18n, matching, paths
from ..ui_messages import ui

from .catalog import _zh_name_of_en, fuzzy_hits
from .endpoints import DATA_DIR, TTL_WM_ITEMS, WIKI_DISP_NAME
from .market_names import (
    _WMItems,
    _match_wm_display_name,
    _tc_wm_display,
    _wm_by_slug,
    match_official_name,
    match_wm_normalized,
    norm_wm_name,
    split_component_query,
)


class MarketSearch:
    # ------------------------------------------------------------------
    # 名称解析（CN 别名 -> WM url_name / wiki 页面）
    # ------------------------------------------------------------------
    def alias_lookup(
        self, query: str, table: str = "wm_items", *, exact: bool = False
    ) -> Optional[str]:
        """本地别名词典精确/模糊匹配。返回 WM url_name 或 None。

        ``exact=True`` 时**只认精确键**、不做双向包含 —— 「官方名优先」的解析链
        必须用它：2026-10-01 玩家报障，riven_items 的包含匹配（长度差 ≤4）让
        官方名「盗贼」(Furis 1.35) 命中别名键「盗贼双枪」(Afuris 1.45)，卡面
        明明写着盗贼、倾向却按 1.45 算。同源纪律见 ``_alias_fuzzy`` 的降级说明。
        """
        q = query.strip().lower()
        table = self._aliases.get(table, {})
        hit = table.get(q)
        if isinstance(hit, str) and hit:
            return hit
        if exact:
            return None
        # 大小写不敏感的包含匹配
        for k, v in table.items():
            if q and (k in q or q in k) and abs(len(k) - len(q)) <= 4:
                return v
        return None

    def _alias_fuzzy(self, query: str, table: str = "wm_items") -> Optional[str]:
        """别名词典的**模糊**匹配（双向包含 + 长度差 ≤4），不含精确键。

        ★ 2026-09-20 从 ``alias_lookup`` 拆出来：解析链里它必须**降级到末尾**。
        它是双向包含 —— 词典键可以是输入的子串（"压迫点" ⊂ "压迫点 p"），
        输入也可以是键的子串，长度差还放宽到 4。放在前面会把官方名一起捞走
        （实测「压迫点 p」经此规则配到 serration「膛线」）。
        """
        q = (query or "").strip().lower()
        # ★ 同 resolve_wm_item：测试用 __new__ 造实例时 _aliases 可能未初始化
        tbl = (getattr(self, "_aliases", None) or {}).get(table, {})
        for k, v in tbl.items():
            if not q or not (k in q or q in k) or abs(len(k) - len(q)) > 4:
                continue
            # ★ 2026-09-24：**单字键**（电/猫/沙/鸟 等战甲单字黑话）只认
            #   「本字 / 本字+p / 本字+prime」三种形态 —— 双向包含会让
            #   「电击伤害」「冰霜」这类正常查询被劫持到 Volt/Frost 上。
            if len(k) == 1 and q not in (k, k + "p", k + "prime", k + " p", k + " prime"):
                continue
            return v
        return None

    _PRIME_SUFFIX = re.compile(r"^(.+?)(?:\s*prime|[pP])$")

    async def _resolve_prime_variant(self, base: str) -> Optional[dict]:
        """黑话+p：解析基础名并优先返回其 Prime 版本（WM 只交易 Prime 战甲）。"""
        item = await self.resolve_wm_item(base)
        if not item:
            return None
        url = item.get("url_name", "")
        if "prime" in url:
            return item
        cand = await self.resolve_wm_item(base + " prime")
        return cand or item

    async def _prime_upgrade(self, base: str) -> Optional[dict]:
        """「基名 + Prime 后缀」→ 该基名的 Prime 条目；找不到返回 **None**。

        三级后备（2026-10-05 立，修「`wm 手枪精通p` 落普通版」——Prime 意图前置用）：
          ① 基名解析结果**已是 Prime** → 直接返回（武器/战甲多数如此：普通版不可交易、
             表里根本没有普通条目，`格拉姆 → gram_prime_set`）
          ② `primed_ + <基名条目 url_name>`（MOD 的固定形态：
             `pistol_gambit → primed_pistol_gambit`）
          ③ `matching.prime_sibling()`（普通版可交易时，Prime 是 `_prime_set` 兄弟）
          ④ 兜底 `resolve(base + " prime")`（官方名精确形态）

        ★ 与 `_resolve_prime_variant` 的区别：**不回落非 Prime 本体** —— 四级全不中
          必须返回 None，让调用方继续原链（保护「表里没有 Prime 版的基名」，
          如 `塞多p`：普通版可交易且无 Prime ⇒ 继续原链落 cedo_set）。
        """
        items = await self.wm_items()
        item = await self.resolve_wm_item(base)
        if item:
            url = item.get("url_name") or ""
            if "prime" in url:
                return item
            primed = _wm_by_slug(items, "primed_" + url)
            if primed:
                return primed
            sib = matching.prime_sibling(item, items)
            if sib:
                return sib
        # ★ 兜底只认**精确**（`resolve_wm_exact`）——用完整模糊链会漏配
        #   （实测「圣剑p」：`resolve("圣剑 prime")` 经 fuzzy_hits 命中「剑风 Prime」
        #   ⇒ primed_reach；而「圣剑」在 WM 里根本不存在，应落未找到）。
        return await self.resolve_wm_exact(base + " prime")

    async def resolve_wm_exact(self, query: str) -> Optional[dict]:
        """**仅精确**解析：官方名精确 / 别名词典精确键，绝不做模糊。

        供「头」部件黑话消歧用（2026-10-02）：模糊链路会把「白霜弹»沾到
        白霜（Frost）Prime 上，导致剥头误判 —— 剥头与否的判据必须只认精确。
        """
        query = (query or "").strip()
        if not query:
            return None
        items = await self.wm_items()
        if hit := _match_wm_display_name(query, items):
            return hit
        url = ((getattr(self, "_aliases", None) or {}).get("wm_items") or {}).get(query.lower())
        if isinstance(url, str) and url:
            if hit := _wm_by_slug(items, url):
                return hit
        return None

    def _wm_families(self, items: list[dict]) -> frozenset:
        """WM 物品官方简中名里的族名集合（按物品表对象缓存）。"""
        if isinstance(items, _WMItems):
            return items.families
        cache = getattr(self, "_wm_family_cache", None)
        if cache and cache[0] is items:
            return cache[1]
        fams = matching.family_prefixes(it.get("zh") or "" for it in items)
        self._wm_family_cache = (items, fams)
        return fams

    async def resolve_wm_item(self, query: str) -> Optional[dict]:
        """把用户输入（中文名/黑话/英文名，可带 p/prime 后缀）解析成 WM 物品。

        ★ 优先级（2026-09-20 重排，修「压迫点 → 膛线」这类错误）：
          1. **官方名精确**（官方简中 / 官方英文 / WM slug）—— 官方名是唯一权威
          2. 别名词典**精确**键（黑话，如「咖喱」）
          3. 常规链路（包含 / 归一化 / 词典模糊 / 拼写模糊）
          4. 黑话 + p / + prime 回退（猴p -> 悟空 Prime 一套）

          以前别名词典（含**双向包含**的模糊匹配）排在最前，官方名会被词典里的
          错映射劫持；现在官方名永远赢，词典错映射不再影响「照官方名输入」的场景。
        """
        query = query.strip()
        if not query:
            return None
        # ★ 重入守卫：第 4 步的回退会递归调用本方法（base 与 base+" prime"），
        #   而 base+" prime" 自己又满足「带 prime 后缀」的条件 —— 于是
        #   「毁灭G prime」→「毁灭G」→「毁灭G prime」… 自激成 RecursionError
        #   （2026-09-20 容器内实测）。守卫让同一查询在调用栈里只解析一次。
        seen = getattr(self, "_prime_seen", None)
        if seen is None:
            seen = self._prime_seen = set()
        # 每个 asyncio 任务有独立调用栈；并发请求（含子任务）不能互相占位。
        key = (asyncio.current_task(), query)
        if key in seen:
            return None
        seen.add(key)
        try:
            return _tc_wm_display(await self._resolve_wm_item_once(query))
        finally:
            seen.discard(key)

    async def _resolve_wm_item_once(self, query: str) -> Optional[dict]:
        """单次解析（不含重入守卫）；递归防护由 resolve_wm_item 负责。"""
        items = await self.wm_items()
        if hit := _match_wm_display_name(query, items):
            return hit
        # 族名后置写法（「收割赋能」→ 官方「赋能·收割」；中文 wiki 常这样写，2026-11-10）：只认精确命中
        for cand in matching.family_suffix_candidates(query, self._wm_families(items)):
            hit = match_official_name(cand, items)
            if hit:
                return hit
        # 别名词典**精确**键（黑话）；模糊降级到后面的链路，避免劫持官方名
        # ★ getattr 兜底：部分测试用 __new__ 造实例，_aliases 可能还没初始化，
        #   这里不能因为「查不到词典键」就把整条解析链炸掉。
        url = ((getattr(self, "_aliases", None) or {}).get("wm_items") or {}).get(query.lower())
        if isinstance(url, str) and url:
            if hit := _wm_by_slug(items, url):
                return hit
        hit = await self._resolve_wm_item_inner(query)
        if hit:
            return hit
        # 常规链路没中：黑话+p / 黑话+prime（猴p -> 悟空 Prime 一套）
        m = self._PRIME_SUFFIX.match(query)
        if m and len(m.group(1).strip()) >= 1:
            return await self._resolve_prime_variant(m.group(1).strip())
        return None

    async def _resolve_wm_item_inner(self, query: str) -> Optional[dict]:
        """基础解析链（官方名精确 / 词典精确键 / 后缀回退已在 resolve_wm_item 试过）。"""
        if not query:
            return None
        items = await self.wm_items()
        low = query.lower()

        def _score(it: dict) -> int:
            tags = set(it.get("tags") or [])
            if "set" in tags:
                return 0
            if not ({"component", "blueprint"} & tags):
                return 1
            return 2

        # 中文名包含 -> slug 包含 -> 归一化
        zh_low = query.lower()
        zh_contains = [it for it in items if it.get("zh") and zh_low in it["zh"].lower()]
        if zh_contains:
            # 包含命中多个时：整套 > 本体（非部件/蓝图）> 部件/蓝图
            return min(zh_contains, key=_score)
        url_contains = [it for it in items if low.replace(" ", "_") in it.get("url_name", "")]
        if url_contains:
            return min(url_contains, key=_score)
        # 归一化匹配：用户输入「Saryn蓝图」这类省略 Prime/空格的部件名
        # （zh「Saryn Prime 蓝图」归一化后正好等于输入）—— 2026-09-14 加
        norm_hit = match_wm_normalized(query, items)
        if norm_hit:
            return norm_hit
        # ★ 2026-10-05：Prime 意图前置（修「手枪精通p → 普通版」玩家报障）——
        #   必须插在 alias 模糊 / difflib / fuzzy_hits **之前**：
        #   ① fuzzy_hits 的中文错别字兜底会把「手枪精通p」当「手枪精通」的错别字
        #      提前 return（池化 |len差|≤2 通过、ratio 8/9=0.889 ≥ 阈值 0.70）；
        #   ② alias 模糊在**带 p 的整串**上会误配（实测「分裂斩斧p」→ split_chamber、
        #      「野马双枪p」→ bronco_prime_set，真值是 scindo/akbronco_prime_set）——
        #      而「基名 + Prime 意图」能确定性给出正确答案。
        #   命中即返回；**全不中必须继续原链**（保护 rifle amp / cold snap
        #   这类「以 p 结尾但非 Prime」的英文名，以及表里没有 Prime 版的基名）。
        _pb = matching.prime_base(query)
        if _pb:
            _up = await self._prime_upgrade(_pb)
            if _up:
                return _up
        # ★ 别名词典模糊**降级到这儿**（2026-09-20）：这条是「双向包含 + 长度差≤4」，
        #   以前排在最前，会把「压迫点 p」里的「压迫点」捞出来配到 serration（膛线）。
        #   现在只有官方名/精确键/包含/归一化都没中时，才允许它兜底。
        alias = self._alias_fuzzy(query)
        if alias:
            # ★ 输入带 p / prime 后缀时，优先返回该物品的 Prime 变体 ——
            #   让「压迫点p」（连写）与「压迫点 p」（带空格）结果一致（2026-09-20）。
            #   找不到 Prime 变体就照常返回原物品（如 sawtooth clip 以 p 结尾也不受影响）。
            # ★ 2026-10-05：口径并入 `matching.prime_base`（含 p版/P版 与混排
            #   「驱逐 Grineerp」）—— 旧正则不认 p版，别名分支会提前返回普通版
            #   （实测「压迫点p版 → pressure_point」）。
            want_prime = (
                bool(re.search(r"(?:^|[^a-z])p(?:版)?$|prime$", query.strip().lower()))
                or matching.prime_base(query) is not None
            )
            # ★ primed 是**物品 dict**，比较时要取它的 url_name（不是拿 dict 去比）
            target = alias
            # ★ 2026-10-05：别名命中的目标**已经是 Prime** 时直接用 —— 旧逻辑还要去
            #   找 `primed_` 前缀 / Prime 兄弟，会把**已正确的答案「升级」成错误答案**
            #   （实测：`wm Garap` → 别名键 `gara` → `gara_prime_set`，被 prime_sibling
            #   带偏成 `akjagara_prime_set`）。这是 2026-09-24「鹦鹉螺p」修复的同族遗漏。
            if want_prime and "prime" not in alias:
                primed = _wm_by_slug(items, "primed_" + alias)
                if primed:
                    target = primed.get("url_name")
                else:
                    # ★ 2026-09-24：`primed_` 是 MOD 的形态；普通版也能交易时
                    #   （哨兵/武器成套上架），Prime 版是 `_prime_set` 这类**兄弟
                    #   条目** —— 旧实现只找 primed_，于是「wm 鹦鹉螺p」落回基础版
                    #   nautilus_set（玩家报障）。改为按名称找 Prime 兄弟。
                    base_it = _wm_by_slug(items, alias)
                    sib = matching.prime_sibling(base_it, items) if base_it else None
                    if sib:
                        target = sib.get("url_name")
            if hit := _wm_by_slug(items, target):
                return hit
        # 中文部件名：「席瓦蓝图」-> 基名「席瓦」先解析出 席瓦&神盾Prime 系，
        # 再按部件词的英文 slug 在同系物品里挑部件（WM 的 zh 名称混拉丁名，
        # 「席瓦蓝图」无法直接字符串命中「席瓦 & 神盾 Prime 蓝图」）
        comp = split_component_query(query)
        if comp:
            base_q, cn_word, en_word = comp
            base_item = await self._resolve_wm_item_inner(base_q)
            if base_item:
                prefix = re.sub(r"_set$", "", base_item.get("url_name", ""))
                cands = [
                    it
                    for it in items
                    if it.get("url_name", "").startswith(prefix)
                    and it.get("url_name") != base_item.get("url_name")
                    and (en_word in it.get("url_name", "") or cn_word in norm_wm_name(it.get("zh")))
                ]
                if cands:
                    return min(cands, key=_score)
        close = difflib.get_close_matches(
            low.replace(" ", "_"), [it.get("url_name", "") for it in items], n=1, cutoff=0.75
        )
        if close:
            return next(it for it in items if it.get("url_name") == close[0])
        close_en = difflib.get_close_matches(
            low, [(it.get("en") or "").lower() for it in items], n=1, cutoff=0.8
        )
        if close_en:
            return next(it for it in items if (it.get("en") or "").lower() == close_en[0])
        # 中文名错别字容忍（波斯顿 -> 伯斯顿）
        zh_names = [(it.get("zh") or "") for it in items]
        zh_hits = fuzzy_hits(query, zh_names, n=1)
        if zh_hits:
            hit = next((it for it in items if it.get("zh") == zh_hits[0]), None)
            if hit:
                hit = dict(hit)
                hit["_fuzzy_from"] = query
                return hit
        return None

    def resolve_lich_weapon(self, query: str, *, fuzzy: bool = True) -> Optional[str]:
        """玄骸武器：本地别名 -> slug。

        ★ 2026-09-18 增强：原来只做**精确**匹配（``dict.get(原样字符串)``），
        用户写「赤毒 海克」（中间带空格）或差一个字就查不到 —— 而玄骸武器的
        名字（赤毒·布拉玛 / 信条·弧电离子枪）各种写法满天飞。
        现在按 精确 → 去空格/大小写 → 模糊（形近字）三级兜。
        """
        table = self._aliases.get("lich_items", {})
        q = (query or "").strip()
        if not q:
            return None
        if not q.isascii():
            from ..game_terms import tc_query_english

            english = tc_query_english(q)
            if english != q:
                slug = matching.normalize_name(english)
                for key, row in self._lich_db().items():
                    if matching.normalize_name(row.get("en", "")) == slug:
                        return key
        if q in table:
            return table[q]
        norm = re.sub(r"[\s·・]+", "", q).lower()
        # 变体等价形态并入（2026-09-23：沙皇赤毒 / kuva沙皇 这类写法）
        forms = {norm} | set(matching.expand_variants(q))
        for k, v in table.items():
            if re.sub(r"[\s·・]+", "", k).lower() in forms:
                return v
        if not fuzzy:
            return None
        # 形近字兜底（「赤毒弧电离子枪」→「赤毒·弧电离子枪」）
        near = fuzzy_hits(
            norm, [re.sub(r"[\s·・]+", "", k).lower() for k in table], n=1, cutoff=0.75
        )
        if near:
            for k, v in table.items():
                if re.sub(r"[\s·・]+", "", k).lower() == near[0]:
                    return v
        return None

    def lich_weapon_info(self, slug: str) -> dict:
        """玄骸武器的类型与官方译名（来自 core/data/lich_weapons.json）。

        返回 ``{"type": "lich"|"sister"|"coda", "en": …, "zh": …}``；
        查不到时按 slug 前缀兜底（kuva_→lich、tenet_→sister、coda_→coda）。
        """
        db = self._lich_db()
        hit = db.get(slug)
        if hit:
            return hit
        pre = (slug or "").split("_")[0]
        kind = {"kuva": "lich", "tenet": "sister", "coda": "coda"}.get(pre, "lich")
        return {"type": kind, "en": slug, "zh": slug}

    def _lich_db(self) -> dict:
        """玄骸武器表（延迟加载 + 缓存；缺文件返回空 dict，不炸）。"""
        cache = getattr(self, "_lich_cache", None)
        if cache is not None:
            return cache
        try:
            self._lich_cache = json.loads(
                (DATA_DIR / "lich_weapons.json").read_text(encoding="utf-8")
            )
        except Exception:  # noqa: BLE001
            self._lich_cache = {}
        return self._lich_cache

    async def wm_riven_weapon_slugs(self) -> set[str]:
        """WM **自家**紫卡武器 slug 集（原始端点，即拍卖端点接受的取值）。

        ★ 与 `wm_riven_weapons()` 的区别：后者合并了本地
        `dispositions_rivenmirror.json` 的 670 条变体补全（按 url_name 去重后
        实际并入 250 条，合并表 670 条；rubico_prime 等在其中），
        那些 slug **拍卖端点不认**（2026-10-05 实测：`weapon_url_name=rubico_prime`
        → **HTTP 400**，`rubico` → 200）。市场路径（`wr`）必须先过这一关。
        """
        raw = await self._wm_v2("/riven/weapons", ttl=TTL_WM_ITEMS) or []
        return {w.get("slug", "") for w in raw if w.get("slug")}

    async def resolve_riven_weapon(self, query: str) -> Optional[dict]:
        """紫卡武器解析：本地别名 + WM v2 紫卡武器表（zh/en），支持 黑话+p。

        2026-09-23 变体解析并入（core/matching）：归一化完全与变体等价两层
        插在「精确」与「子串」之间（赤毒沙皇=赤毒 沙皇、kuva沙皇、沙皇赤毒）。
        ★ p/P 后缀**优先返回变体条目**（紫卡分析按变体算倾向；表中确无该变体
        条目时返回 None，绝不冒充本体值）。
        ★ 2026-10-05 实测口径（勿再踩）：**运行期表 = WM v2 原始端点（420 条）
        + 本地 `dispositions_rivenmirror.json` 670 条补全按 url_name 去重后并入
        （实际新增 250 条）⇒ 合并表 **670 条**（容器内 `wm_riven_weapons()` 实测）**——
        所以 `rubico_prime` **在表里**（拿原始端点验会得出「只挂母武器」的假象）。
        市场路径（`wr`）另有「剥到母武器」口径，见 `market.py::_h_wr`。
        """
        query = query.strip()
        if not query:
            return None
        return self._resolve_riven_from_table(query, await self.wm_riven_weapons())

    def _resolve_riven_from_table(self, query, weapons):
        from .. import riven_modes

        if names := riven_modes.names_for_query(query):
            hits = matching.riven_tc_rows(names, weapons)
            if len(hits) == 1:
                return hits[0]
            if len(names) != 1 or hits:
                return None
            # 组合枪腔体有英文家族名，运行表可能只列主要/次要模式。
            query = names[0]
        # 官方全名精确命中先于「p = Prime」简写：英文名本身以 p 结尾的武器
        # （如 Arbucep）此前会被拆成「Arbuce + p」再找 Prime 变体 ⇒ 查不到
        _low0 = query.lower().replace(" ", "_")
        for w in weapons:
            if w.get("zh") == query or (w.get("en") or "").lower().replace(" ", "_") == _low0:
                return w
        if not query.isascii() and i18n.locale_view("tc"):
            from .. import game_terms as _gt

            tc_en_names = {matching.normalize_name(en) for _, _, en in _gt.tc_name_matches(query)}
            if tc_en_names:
                hits = [
                    w for w in weapons if matching.normalize_name(w.get("en") or "") in tc_en_names
                ]
                if len(hits) == 1:
                    return hits[0]
        m = self._PRIME_SUFFIX.match(query)
        if m and len(m.group(1).strip()) >= 1:
            base = self._resolve_riven_from_table(m.group(1).strip(), weapons)
            if base:
                # 2026-09-23 去掉「回落 base」：倾向/紫卡按变体分别计算，
                # 表中确无该变体条目时返回 None（未找到），绝不冒充本体值。
                # ★ 市场路径（wr）另行「剥到母武器」，见 market.py::_h_wr。
                # 母名本身已解析到 Prime 条目（只有 Prime 版的武器，如「悦音」→ 悦音 Prime）
                # ⇒ 「悦音p」就是它，不再去找「Prime 的 Prime」
                if matching.normalize(base.get("en") or "").endswith("prime"):
                    return base
                return matching.prime_sibling(base, weapons)
        # ★ 2026-10-01：**官方名精确匹配先于别名词典**。别名表的「双向包含」
        #   会让官方名被别名键捞走：实测「盗贼」(Furis, 1.35) 命中别名键
        #   「盗贼双枪」(Afuris, 1.45)，卡面写着盗贼、倾向却按 1.45 算，
        #   于是四条数值全落 0% 并误报「倾向调整前洗出的老卡」（玩家报障）。
        #   别名的**模糊**匹配统一降级到链尾（与 _alias_fuzzy 同一条纪律）。
        low = query.lower().replace(" ", "_")
        for w in weapons:
            if w.get("zh") == query or (w.get("en") or "").lower() == low:
                return w
        # 别名**精确键**（黑话/无中点写法，如「棱晶空刃」→ prisma_skana）
        alias = self.alias_lookup(query.lower(), "riven_items", exact=True)
        if alias:
            for w in weapons:
                if w.get("url_name") == alias:
                    return w
        # 归一化完全（去空格/分隔符/大小写；不抹 prime）
        nq = matching.normalize(query)
        if nq:
            for w in weapons:
                if nq in (
                    matching.normalize(w.get("zh") or ""),
                    matching.normalize(w.get("en") or ""),
                ):
                    return w
            # 变体等价（p→prime / 语序互换 / zh↔en token）——只做等价变形，
            # 绝不剥 token 配 base（倾向按变体分算）
            forms = set(matching.expand_variants(query)) - {nq}
            if forms:
                for w in weapons:
                    if (
                        matching.normalize(w.get("zh") or "") in forms
                        or matching.normalize(w.get("en") or "") in forms
                    ):
                        return w
        for w in weapons:
            if low in w.get("url_name", "") or query in (w.get("zh") or ""):
                return w
        # 归一化子串（**唯一命中才采纳**）：玩家常省略官方名里的间隔号 / 后缀，
        #   如「赤毒努寇」「信条弧电」——上一步按原文比，「赤毒努寇」不是
        #   「赤毒·努寇微波枪」的子串（中间隔着「·」）。多个命中时不猜，交给后面的模糊兜底。
        if nq and len(nq) >= 2:
            sub = [
                w
                for w in weapons
                if nq in matching.normalize(w.get("zh") or "")
                or nq in matching.normalize(w.get("en") or "")
            ]
            if len({w.get("url_name") for w in sub}) == 1:
                return sub[0]
        close = difflib.get_close_matches(
            low, [w.get("url_name", "") for w in weapons], n=1, cutoff=0.7
        )
        if close:
            return next(w for w in weapons if w.get("url_name") == close[0])
        # 中文名错别字容忍
        zh_hits = fuzzy_hits(query, [(w.get("zh") or "") for w in weapons], n=1)
        if zh_hits:
            hit = next((w for w in weapons if w.get("zh") == zh_hits[0]), None)
            if hit:
                hit = dict(hit)
                hit["_fuzzy_from"] = query
                return hit
        # ★ 2026-09-24 兜底：卡面识别会把「武器名 + 紫卡自命名」连写或音译
        #   进武器名（「翁 Acri-paracron」→「翁洛奇亚鲁姆」、「初始 翁」），
        #   精确/归一化/形近都捞不回来。最后一跳：在**归一化输入**里找最长的
        #   已知武器名（中/英都试），命中即用并标 _fuzzy_from（卡面注明来源）。
        nq_in = matching.normalize(query)
        if nq_in:
            best: tuple[int, dict] | None = None
            for w in weapons:
                for cand in (w.get("zh") or "", w.get("en") or ""):
                    nc = matching.normalize(cand)
                    if nc and nc in nq_in and (best is None or len(nc) > best[0]):
                        best = (len(nc), w)
            if best:
                hit = dict(best[1])
                hit["_fuzzy_from"] = query
                return hit
        # 链尾最后一跳：别名词典的**模糊**匹配（双向包含 + 长度差 ≤4）——
        # 只做兜底，绝不抢在官方名前面（2026-10-01 盗贼/盗贼双枪事故）。
        falias = self._alias_fuzzy(query, "riven_items")
        if falias:
            for w in weapons:
                if w.get("url_name") == falias:
                    return w
        return None

    async def nearmiss_riven_weapons(self, query: str, n: int = 4) -> list[dict]:
        """与 ``query`` **等长且恰有 1 个字不同** 的紫卡武器（近形字候选）。

        ★ 2026-10-07 为何需要它：`fuzzy_hits` 的 2 字档阈值 0.75，而两个字
        「只差一个」的 difflib ratio 恰好 **0.5** ⇒ 永远命中不了。线上报障
        （2026-10-07 三次：10:59 / 17:11 / 17:13）卡面「冰凇」被 OCR 读成
        「冰松」⇒ 纯图路径整卡失败（该卡无手输名可兜底）。

        这里只做**候选生成**（字面近似），是否采纳交给调用方用**卡面数值可行性**
        （`riven_analysis.disp_feasible`）当闸门 —— 保证不是纯字面替换：表里
        真实存在的近形对（如 绝路/绝望）也会被列出来，可行性能挡住错配。
        """
        q = (query or "").strip()
        if len(q) < 2:
            return []
        out: list[dict] = []
        from ..riven_rating import weapon_label

        for w in await self.wm_riven_weapons():
            names = [(w.get("zh") or "").strip()]
            if i18n.uses_tc_pack():
                name = weapon_label(w)
                if name != ui("term.missing"):
                    names.append(name)
            if any(
                len(name) == len(q) and sum(a != b for a, b in zip(name, q)) == 1 for name in names
            ):
                out.append(w)
                if len(out) >= n:
                    break
        return out

    async def suggest_riven_weapons(self, query: str, n: int = 3) -> list[str]:
        """给「未找到」的紫卡武器查询提供候选。

        fuzzy（错别字容忍）未命中时再做**子串匹配**：像「棱晶欧玛」这种
        变体前缀写法，WM 紫卡表里只有母武器「欧玛」，fuzzy 距离不够但
        子串能命中。
        """
        weapons = await self.wm_riven_weapons()
        if i18n.uses_tc_pack():
            from ..riven_rating import weapon_label

            missing = ui("term.missing")
            names = [name for w in weapons if (name := weapon_label(w)) != missing]
        else:
            names = [(w.get("zh") or w.get("en") or w.get("url_name", "")) for w in weapons]
        hits = fuzzy_hits(query, names, n=n)
        if not hits:
            hits = [nm for nm in names if nm and nm in query][:n]
        return hits

    @staticmethod
    def _family_match(base_zh: str, base_en: str, zh: str, en: str) -> bool:
        """判断 zh/en 是否属于「母武器」base 的同一家族（变体）。

        ★ 2026-10-02：判据换成 **DE 官方 `parentName` 谱系**（唯一权威 =
        `core/data/de/riven_families.json`，统一经 `matching.family_key` 读取）。
        中文只用于显示、**永不参与判定**（`base_zh` / `zh` 仅为形参兼容）；
        英文名不在表里先剥变体词再查，仍不在 ⇒ 退回英文主干；英文为空 ⇒
        不入家族（宁可少列，不可错列）。
        旧版「中文主干相等 **或** 英文主干相等」双分支会让 `Dex 盗贼双枪`
        （官方 parentName 指向 Afuris）**同时**并进 Furis 族 —— 玩家报障。
        """
        index = matching.family_index_snapshot()
        kb = matching.family_key(base_en, index)
        k = matching.family_key(en, index)
        return bool(kb and k and kb == k)

    async def riven_family(self, weapon: dict) -> list:
        """同一武器家族的变体（棱晶/Prime/亡魂/赤毒…）及其**取消前的旧**倾向。

        ★ 2026-10 DE 取消倾向后只剩一个用途：卡面数值按 1.2 对不上时，看它是否吻合
        家族某成员的旧倾向 ⇒ 判「倾向取消前的旧截图」。wiki 表已冻结（不再重抓）。

        ★ 2026-10-03 重写（变体倾向只准取自本地 wiki 表）：
          · 家族关系 = DE 官方 parentName 表（core/data/de/riven_families.json）；
          · 倾向值   = 本地 wiki 快照（core/data/de/wiki_disp.json）；
          · 展示名   = 本地三表级联（拿不到就退回英文名，**绝不丢候选**）。
        旧实现遍历 WM 物品表找变体名 —— 玄骸武器本体不可交易（WM 全量 3892 条
        里 0 条武器）⇒ 赤毒/信条/终幕变体永远列不出候选（「鳄神」卡反推 0.8
        = 赤毒·鳄神 无匹配 ⇒ 被误判成「倾向调整前洗出的老卡」）。不再依赖 WM，
        也省掉一次 2.5MB 物品表拉取。
        返回 [(展示名, 倾向), ...]，按倾向升序。
        """
        base_en = (weapon.get("en") or "").strip()
        table = (self._load_json_file(paths.read_path(WIKI_DISP_NAME)) or {}).get("disp") or {}
        if not table or not base_en:
            return []
        index = matching.family_index_snapshot()
        by_name = index[0]
        root = matching.family_key(base_en, index)
        from ..riven_rating import weapon_label

        found: dict[str, float] = {}
        for en, r in by_name.items():
            if r != root or en.lower() == base_en.lower():
                continue  # 非本族成员 / 自身
            v = table.get(en.strip().lower())  # ★ 本地 wiki 表（键=小写英文）
            if v is None:
                continue
            # 繁中用英文身份去重，显示名不参与家族关系或数值判断。
            found.setdefault(en if i18n.uses_tc_pack() else _zh_name_of_en(en) or en, v)
        rows = sorted(found.items(), key=lambda kv: kv[1])
        if i18n.uses_tc_pack():
            return [(weapon_label({"en": en}), value) for en, value in rows]
        return rows
