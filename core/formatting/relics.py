"""遗物查询与按纪元分组。"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from typing import Optional

from .. import i18n
from ..card_document import CardPage
from ..display_values import _TC_RELIC_ETERNA, tier_cn
from ..ui_messages import ui
from ..worldstate.tiers import (
    TIER_CN,
    ERA_SLUGS as _RELIC_TIER_CN2EN,
    ERA_NAMES as _RELIC_TIER_EN2CN,
)

from .common import page_window


_RELIC_TITLE_EN = {
    "遗物列表": "Relic List",
    "遗物入库": "Relics Entering the Vault",
    "遗物出库": "Relics Leaving the Vault",
}


def _relic_title(title: str) -> str:
    """遗物列表卡标题：英文模式把常用中文标题换成英文（「遗物列表：先锋（12 把）」带后缀的同理）。"""
    if not i18n.is_en():
        return title
    for zh_t, en_t in _RELIC_TITLE_EN.items():
        if title.startswith(zh_t):
            rest = title[len(zh_t) :]
            rest = re.sub(r"[：:]\s*", ": ", rest, count=1)
            rest = re.sub(
                r"\s*[（(](\d+) 把[)）]",
                lambda m: f" ({m.group(1)} relic{'' if m.group(1) == '1' else 's'})",
                rest,
            )
            return en_t + rest
    return title


def _tier_key(t: str) -> str:
    """纪元归一成中文键（分组 / 排序用）：Lith → 古纪，其余原样。"""
    return _RELIC_TIER_EN2CN.get(t, t)


def _tier_disp(t: str) -> str:
    """纪元展示名与排序键分开，繁中取客户端的纪元语言键。"""
    if i18n.uses_tc_pack():
        return ui("relic.other_tier") if t == "其他" else tier_cn(t)
    if not i18n.is_en():
        return t
    if t == "其他":
        return "Other"
    return _RELIC_TIER_CN2EN.get(t, t).title() if t in _RELIC_TIER_CN2EN else t


def fmt_prime_relics(
    rows: list[dict], title: str = "遗物列表", page: int = 1, page_size: int = 10
) -> tuple[str, list[str]]:
    """遗物列表 / 出入库状态，带翻页与掉落位置。

    语义（沿用社区习惯，与游戏内「入库/出库」一致）：
      · **出库** = 已从金库放出，**当前可以掉落**（unvaulted）
      · **入库** = 已收回金库，**当前不能刷取**（vaulted）

    Args:
        rows: ``[{"cn", "tier", "unvaulted", "sources"}]``。
        title: 卡片标题。
        page: 页码，从 1 开始。
        page_size: 每页条数。

    Returns:
        ``(标题含页码, 行列表)``。
    """
    title = _relic_title(title)
    if not rows:
        return (title, [ui("relic_list.empty")])
    total = len(rows)
    pages = max(1, (total + page_size - 1) // page_size)
    page = max(1, min(page, pages))
    chunk = rows[(page - 1) * page_size : page * page_size]

    lines: list[str] = []
    for i, r in enumerate(chunk, (page - 1) * page_size + 1):
        drop = bool(r.get("unvaulted"))
        tag = ui("relic_list.tag_droppable" if drop else "relic_list.tag_vaulted")
        lines.append(f"{i}. [{tag}] {r.get('cn', '?')}　{r.get('tier', '')}".rstrip())
        src = r.get("sources") or []
        if src:
            more = r.get("source_total", len(src)) - len(src)
            tail = ui("relic_list.sources_total", total=r["source_total"]) if more > 0 else ""
            lines.append(
                ui(
                    "relic_list.drops_line",
                    sources=ui("common.section_separator").join(src),
                    tail=tail,
                )
            )
        elif not drop:
            lines.append(ui("relic_list.drops_vaulted"))
    lines.append(ui("relic_list.page_footer", page=page, pages=pages, total=total))
    lines.append(ui("relic_list.vault_legend"))
    return (
        ui("relic_list.page", title=title, page=page, pages=pages, total=total),
        lines,
    )


# 遗物纪元的固定展示顺序（DE 的 5 个常规纪元 + 特殊）。
# ⚠️ 命名务必与上面裂隙用的 `_TIER_ORDER`（英文纪元 → 序号字典）区分开：
#    2026-09-17 这里曾误用同名 `_TIER_ORDER`，把上面那个字典**覆盖**成元组，
#    导致 fmt_fissures 运行时 `'tuple' object has no attribute 'get'` 崩溃
#    （裂隙指令线上报错）。同模块内不要给不同结构复用同一个模块级名字。
_RELIC_TIER_ORDER = ("古纪", "前纪", "中纪", "后纪", "安魂", "全能")

# 每行并排几个遗物名。**实测得出，不要凭感觉改**：
# 正文 30px（NotoSansCJK）下「古纪 A12」实测 119px、最长「前纪 N11」123px，
# 列对齐模型的总宽 = Σ列宽 + 24×(列数-1)，9 列 = 1245px，刚好落在列对齐
# 安全阀的可用宽度（W - 178 = 1322，W 上限 1500）之内；10 列 = 1377px 会
# 触发安全阀整体放弃对齐。要改列数请先跑 scripts/bench_relic_grid.py 重测。
_TIER_PER_LINE = 12

_RELIC_CN_TIERS = tuple(_RELIC_TIER_EN2CN.values())

_RELIC_CODE_RE = re.compile(r"^([A-Za-z])(\d{1,2})$")

# 遗物名后缀：DE 官方给的是「古纪 S1 遗物」，英文 wiki/掉落表给的是
# 「Axi S20 Relic」—— 两种后缀都要能剥掉，否则代号里混进「Relic」
# 会匹配不上（relic_en_key 会直接返回空串）。
_REL_SUFFIX_RE = re.compile(r"\s*(?:遗物|relics?)\s*$", re.I)

_RELIC_TIGHT_RE = re.compile(r"^(古纪|前纪|中纪|后纪|安魂|全能|先锋)\s*([A-Za-z]\d{1,2})$")


def relic_cn(name: str) -> str:
    """把各种写法的遗物名统一成「古纪 A1」形式（官方简中口径）。

    必须吃得下这些历史写法（各处来源不一）：
      ``古纪 Lith A1``  —— ``relic_index.json`` / ``relic_inverse.json`` 的键
      ``Lith A1``       —— 掉落表键、外部来源
      ``古纪 S1 遗物``  —— DE ``name_zh.json`` 的官方写法
      ``后纪A2``        —— 用户输入（无空格）
    认不出来的原样返回，**不猜**。
    """
    raw = (name or "").strip()
    if not raw:
        return raw
    s = _REL_SUFFIX_RE.sub("", raw).strip()
    m = _RELIC_TIGHT_RE.match(s)  # 「后纪A2」这种没有空格的
    if m:
        return f"{_tier_disp(m.group(1))} {m.group(2).upper()}"
    toks = s.split()
    tier = ""
    if toks and toks[0] in _RELIC_CN_TIERS:
        tier = toks.pop(0)
    if toks and toks[0] in _RELIC_TIER_EN2CN:
        tier = _RELIC_TIER_EN2CN[toks.pop(0)]
    if not tier:
        return raw
    code = " ".join(toks).strip().upper()
    return f"{_tier_disp(tier)} {code}".strip()


def _relic_sort_key(name: str):
    """遗物名的自然序：A1 < A2 < … < A10（直接按字符串排会得到 A1/A10/A11/A2）。"""
    m = _RELIC_CODE_RE.match(name.split()[-1]) if name else None
    if m:
        return (1, m.group(1), int(m.group(2)))
    return (0, name, 0)


_TC_RELIC_SUFFIX = "遺物"

_TC_RELIC_TIERS = {
    "古紀": "古纪",
    "前紀": "前纪",
    "中紀": "中纪",
    "後紀": "后纪",
    "鎮魂": "安魂",
    "全紀": "全能",
    "先鋒": "先锋",
}


def relic_en_key(name: str) -> str:
    """遗物名 → 掉落库/AH 口径的键前缀（``后纪 Axi A12`` / ``古纪 A12`` / ``Axi A12`` → ``axi a12``）。

    掉落表（``drops.json`` 的 ``relic_drops``）与阿耶商店接口给的键都是
    「英文纪元小写 + 代号小写」这种形式（``lith a12``）。卡面用的是中文
    「古纪 A12」，两边要能对上，否则状态判定全错 —— 这里统一转一次。

    常规代号为字母加一至两位数字，安魂另有 I–IV 和 Eterna。未知代号返回空串。
    """
    raw = unicodedata.normalize("NFKC", name or "").strip().removesuffix(_TC_RELIC_SUFFIX)
    raw = _REL_SUFFIX_RE.sub("", raw).strip().title()
    for tc, zh in _TC_RELIC_TIERS.items():
        if raw.startswith(tc):
            raw = zh + raw[len(tc) :]
            break
    requiem = re.fullmatch(
        rf"(?:安魂\s*(?:Requiem\s*)?|Requiem\s*)(I{{1,3}}|IV|Eterna|永恒|{_TC_RELIC_ETERNA})",
        raw,
        re.I,
    )
    if requiem:
        code = "eterna" if requiem[1] in {"永恒", _TC_RELIC_ETERNA} else requiem[1].lower()
        return f"requiem {code}"
    compact = re.fullmatch(r"([A-Za-z]+)([A-Za-z]\d{1,2})", raw)
    toks = [compact[1].title(), compact[2]] if compact else raw.split()
    if not toks:
        return ""
    tight = _RELIC_TIGHT_RE.match(" ".join(toks))  # 「后纪A2」没有空格的写法
    if tight:
        return f"{_RELIC_TIER_CN2EN[tight.group(1)]} {tight.group(2).lower()}"
    tier = ""
    if toks[0] in _RELIC_TIER_EN2CN:  # 英文纪元在前：Axi A20
        tier = _RELIC_TIER_EN2CN[toks.pop(0)]
    elif toks[0] in _RELIC_CN_TIERS:  # 中文纪元在前：古纪 A12
        tier = toks.pop(0)
        if toks and toks[0] in _RELIC_TIER_EN2CN:
            # 「古纪 Lith A12」（relic_inverse 存的写法）再吃掉一段英文纪元
            tier = _RELIC_TIER_EN2CN[toks.pop(0)]
    code = " ".join(toks).strip()
    if not tier or not _RELIC_CODE_RE.fullmatch(code):
        return ""
    return f"{_RELIC_TIER_CN2EN.get(tier, tier.lower())} {code.lower()}"


# 推荐刷取行能容纳的显示宽度（以「全角字符」为单位）。
# 实测：25px 注脚下可用宽度 1366px ≈ 55 个全角字符；19 个推荐点里最长的一行
# （后纪）是 53.5 个 —— 卡在临界值上会折行、尾行只剩几个字。
# 留 4 个字符余量，放不下就少放一个点（宁可少推荐也不让注释折行）。
_HINT_MAX_CELLS = 51


def _hint_cells(s: str) -> int:
    """字符串的显示宽度（全角记 1，半角记 0.5），用于估算是否放得下一行。"""
    import unicodedata

    return sum(2 if unicodedata.east_asian_width(c) in ("F", "W") else 1 for c in s)


def _fit_hints(hints: list[str], prefix: str = "※ 推荐刷取：") -> list[str]:
    """按显示宽度裁剪推荐刷取点，保证注脚行不折行。

    Args:
        hints: 候选推荐点。
        prefix: ``※`` 行前缀 —— 宽度要算进去（部件反查卡的前缀带纪元名，
            比出库卡的长，用同一个常量会放多一个点然后折行）。
    """
    if i18n.is_en():
        from ..drops import place_en

        hints = [place_en(hint) for hint in hints]
    out: list[str] = []
    used = _hint_cells(prefix)
    for h in hints:
        w = _hint_cells(h) + _hint_cells(" ｜ ")
        if out and used + w > _HINT_MAX_CELLS * 2:
            break
        out.append(h)
        used += w
    return out or hints[:1]


def fmt_relic_by_tier(
    rows: list[dict],
    title: str = "遗物列表",
    page: int = 1,
    page_size: int = 90,
    farm_hints: Optional[dict[str, list[str]]] = None,
    specials: Optional[dict[str, str]] = None,
    *,
    semantic: CardPage | None = None,
    status: str = "",
) -> tuple[str, list[str]]:
    """遗物按**纪元**分组展示（2026-09-17 维护者要求）。

    与 :func:`fmt_prime_relics` 的分工：
      · 后者逐条列「掉落位置」，适合单查某个遗物；
      · 本函数用于**批量列表**，不再输出掉落位置 —— 那会把同一批星球/节点
        重复贴几十遍（用户：「列出一大堆重复星系没啥用阿」），
        改为同一纪元的遗物名并排紧凑排布，一屏看清「这个纪元有哪些遗物」。

    Args:
        rows: ``[{"cn": "古纪 Lith A1", "tier_cn": "古纪"}]``（``tier_cn``
            缺省时从 ``cn`` 首个 token 推断）；``cn`` 会经 :func:`relic_cn`
            统一成「古纪 A1」。
        page: 页码，从 1 开始。
        page_size: 每页遗物数（默认 90 ≈ 10 行 9 列）。
        farm_hints: ``{纪元: ["虚空 · Taranis · 防御", …]}`` 推荐刷取点，
            来自 :func:`core.drops.relic_farm_hints`（数据驱动）。只在出库卡传。
        specials: ``{遗物名: "仅阿耶兑换"}`` 这类**特殊获取渠道**说明，会在该
            纪元下单独起一行标出（维护者要求：「有一部分遗物只要指定位置能获取，
            那种单独去标记」）。
    """
    if semantic is None:
        title = _relic_title(title)
    card = semantic or CardPage("relic", "relic_list", "VOID RELICS")
    lines: list[str] = []
    if status:
        card.section(lines, status, role="relic_status")
    if not rows:
        lines.append(ui("relic_list.empty"))
        return title, lines

    unknown_names = {relic_cn(r["cn"]) for r in rows if r.get("state") == "unknown"}
    groups: dict[str, list[str]] = {}
    for r in rows:
        cn = relic_cn(r.get("cn") or "?")
        tier = _tier_key((r.get("tier_cn") or "").strip()) or (
            _tier_key(cn.split()[0]) if " " in cn else "其他"
        )
        groups.setdefault(tier, []).append(cn)

    order = [t for t in _RELIC_TIER_ORDER if t in groups] + [
        t for t in groups if t not in _RELIC_TIER_ORDER
    ]

    # 平铺成 (纪元, 显示名) 后分页；显示名 = 完整中文名（含纪元），
    # 自然序排列（A1 < A2 < … < A10，直接字符串排会得到 A1/A10/A11/A2）。
    flat: list[tuple[str, str]] = []
    for t in order:
        for cn in sorted(groups[t], key=_relic_sort_key):
            flat.append((t, cn))

    total = len(flat)
    page, pages = page_window(page, total, page_size)
    card.page_position = (page, pages)
    chunk = flat[(page - 1) * page_size : page * page_size]
    if semantic:
        semantic.records.extend(
            {
                "tier": TIER_CN.get(t, t).casefold(),
                "relic": relic_en_key(relic),
                "unknown": relic in unknown_names,
            }
            for t, relic in chunk
        )

    if semantic:
        semantic.total = total
    summary = " · ".join(f"{_tier_disp(t)} {len(groups[t])}" for t in order)
    lines.append(
        ui(
            "relic_list.summary_one" if total == 1 else "relic_list.summary_many",
            total=total,
            summary=summary,
        )
    )
    cur, buf = None, []

    def _flush_buf():
        if buf:
            card.grid(lines, buf)
            buf.clear()

    # 该纪元的两个补充行（只在出库卡传参时出现）。
    # ★ 2026-10-11 第二步改版：作为该纪元面板里的「从属行」（行首缩进、不带 ※）——
    #   旧版每个纪元都插两条 ※ 注脚，注脚散落在卡中间。
    # ★ 注意：这里刻意**不用全角空格**分隔 —— 全角空格会参与渲染层的
    #   列宽计算，混进去会把表格宽度算爆、触发安全阀放弃列对齐。
    def _tier_notes(t: str):
        if specials:
            hits = [(n, specials[n]) for n in groups.get(t, []) if n in specials]
            if hits:
                # 按原因分组：同一原因（如「仅阿耶兑换」）只写一次，
                # 否则「后纪 H5 仅阿耶兑换；…；后纪 A12 仅阿耶兑换」会把
                # 这一行撑到两行（实测 1829px，可用只有 1352px）。
                by_reason: dict[str, list[str]] = {}
                for n, why in hits:
                    if i18n.is_en() and not i18n.uses_tc_pack():
                        from ..drops import place_en

                        why = place_en(why)
                    by_reason.setdefault(why, []).append(n)
                shown = ui("common.section_separator").join(
                    ui(
                        "relic_list.special_item",
                        names=ui("common.list_separator").join(ns),
                        reason=why,
                    )
                    for why, ns in by_reason.items()
                )
                lines.append(ui("relic_list.special_channels", items=shown))
        _fh = (farm_hints or {}).get(t) or (farm_hints or {}).get(_tier_disp(t))
        if _fh:
            _pre = ui("relic_list.suggested_farming")
            lines.append(_pre + " ｜ ".join(_fit_hints(_fh, prefix=_pre)))

    # 每行放几个：整段都在本页时**按行数均分**，不要出现「9 个一行 + 1 个
    # 孤零零」（10 个条目排成 9+1 时右半边空一大片，玩家说「浪费空间」）。
    def _per_line(count: int) -> int:
        if count <= _TIER_PER_LINE:
            return max(1, count)
        rows = (count + _TIER_PER_LINE - 1) // _TIER_PER_LINE
        return (count + rows - 1) // rows

    def _short(t: str, name: str) -> str:
        # 面板标题已写明纪元：格内只写代号（A1），不再每格重复「古纪」（全行相同的列不写）
        _td = _tier_disp(t)
        return name[len(_td) :].strip() if name.startswith(_td + " ") else name

    chunk_counts = Counter(t for t, _ in chunk)
    per_line = _TIER_PER_LINE
    for t, short in chunk:
        if t != cur:
            if cur is not None:
                _flush_buf()
                _tier_notes(cur)
            cur = t
            card.section(
                lines,
                ui("relic_list.group", tier=_tier_disp(t), count=len(groups[t])),
                role="relic_tier",
            )
            per_line = _per_line(chunk_counts[t])
        buf.append(_short(t, short) + ("?" if short in unknown_names else ""))
        if len(buf) >= per_line:
            _flush_buf()
    _flush_buf()
    if cur is not None:
        _tier_notes(cur)

    card.page_line = len(lines)
    lines.append(ui("relic_list.tier_page_footer", page=page, pages=pages))
    return (
        ui("relic_list.page", title=title, page=page, pages=pages, total=total),
        lines,
    )
