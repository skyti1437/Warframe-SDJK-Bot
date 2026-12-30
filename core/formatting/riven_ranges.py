"""紫卡区间与词条分析的展示。"""

from __future__ import annotations

import json
from typing import Optional

from .. import i18n
from ..ui_messages import ui

from .riven_stats import _range_txt, _riven_range_text, _stat_name
from .splice import _riven_price_lines, _riven_splice_lines, riven_splicer_name


_DISP_DOTS = {5: "●●●●●", 4: "●●●●○", 3: "●●●○○", 2: "●●○○○", 1: "●○○○○"}


def _disp_dots(disposition: float) -> str:
    """倾向值 → 五档圆点（与 wiki「倾向」星级同口径）。"""
    stars = next(
        (v for lo, v in ((1.31, 5), (1.11, 4), (0.9, 3), (0.7, 2), (0.5, 1)) if disposition >= lo),
        1,
    )
    return _DISP_DOTS.get(stars, "?")


def _combo_label(c: tuple[int, int], locale=None) -> str:
    """组合标签：中文「3正1负」/ 英文「3 Pos 1 Neg」。"""
    if c == (2, 0):
        return ui("riven.ranges.combo_two_positive", locale)
    if c == (2, 1):
        return ui("riven.ranges.combo_two_positive_negative", locale)
    if c == (3, 0):
        return ui("riven.ranges.combo_three_positive", locale)
    if c == (3, 1):
        return ui("riven.ranges.combo_three_positive_negative", locale)
    return ""


_RIVEN_COMBO_ZH = {combo: _combo_label(combo, "zh") for combo in ((2, 0), (2, 1), (3, 0), (3, 1))}

_RIVEN_COMBO_HINT = {(2, 0): "2+", (2, 1): "2+1-", (3, 0): "3+", (3, 1): "3+1-"}

# 「词条范围」的四种组合（**列顺序 = 卡面默认顺序**）；用户指定哪个就提到首列并高亮
_RIVEN_COMBO_COLS = ((3, 1), (3, 0), (2, 1), (2, 0))

# 组合 → 染段字母（见 core/render.py 的 _SPAN_COLORS / _SPAN_DIM）。
# ★ 颜色跟**组合**走、不跟列位置走：指定组合提到首列后颜色不变；渲染层再按
#   「是否指定列」选全饱和（a/m/y/t）或与 INK_DIM 各半的次列变体（d/e/f/h）。
#   暖冷分组 = 有没有负词条槽：带负用暖色（AMBER / MAGENTA）、无负用冷色（CYAN / STEEL）。
_RIVEN_COMBO_SPAN = {(3, 1): "a", (2, 1): "m", (3, 0): "y", (2, 0): "t"}


def fmt_riven_ranges(
    weapon: str,
    cls: str,
    combo: tuple[int, int],
    pos: list[str],
    spliced: list[str],
    neg: list[str],
    unconfirmed: set,
    *,
    only: Optional[list[str]] = None,
    dropped: Optional[list[str]] = None,
    survey: Optional[dict] = None,
    negative_unconfirmed: Optional[set[str]] = None,
    stat_multipliers: Optional[dict] = None,
) -> tuple[str, list[str]]:
    """「词条范围」卡：按武器列出紫卡每条词条在**四种组合**下的卡面取值区间。

    只显示当前统一倾向（`RA.UNIFIED_DISPOSITION` = 1.2，2026-10 起 DE 取消旧倾向）。

    版面：三段（正面 / 融合词条·正面 / 负面），每段一张**五列表**——
    ``词条 | 3正1负 | 3正 | 2正1负 | 2正``。用户指定了组合就把那一列提到首列并**高亮**
    （渲染层用金色染段标记；纯文字模式取不到颜色，改成只出那一列 + 一行提示）。
    负面段只有 ``3正1负`` / ``2正1负`` 两列有值（``3+`` / ``2+`` 没有负词条槽）⇒ 只出这两列。

    数据经 `§RANGES{json}` 机器行交给渲染层（见 core/render.py 的「词条范围」一节）——
    与 `§CHART` / `⟦tents⟧` 同一套做法：格式层只产出机器行，文本模式展开回单列。

    Args:
        weapon: 展示用武器名。
        cls: 基值列名（rifle / shotgun / pistol / archgun / melee）。
        combo: 用户指定（或默认）的 ``(正词条数, 负词条数)``。
        pos / spliced / neg: 三段各自的词条 id（已按武器过滤）。
        unconfirmed: 物理「未确认」词条 id（卡上标「?」）。
        negative_unconfirmed: 负面单独的未确认集合，省略时沿用 unconfirmed。
        only: 用户显式点名的词条（非空时卡上注明已过滤）。
        dropped: 用户点名了、但该武器刷不出（或被过滤掉）的词条展示名。
    """
    from .. import riven_analysis as RA

    disp = RA.UNIFIED_DISPOSITION
    # 列顺序：指定组合提到首列（仍出全部四列）
    cols = list(_RIVEN_COMBO_COLS)
    if combo in cols:
        cols.remove(combo)
        cols.insert(0, combo)

    def _cell(sid: str, c: tuple[int, int], *, negative: bool) -> str:
        lo, hi = RA.stat_range(
            sid, cls, disp, c[0], c[1], negative=negative, stat_multipliers=stat_multipliers
        )
        if lo is None:
            return "—"
        return _riven_range_text(RA, sid, lo, hi, negative=negative)

    neg_unc = unconfirmed if negative_unconfirmed is None else negative_unconfirmed
    lines: list[str] = []
    for label, sids, is_neg in (
        (ui("riven.ranges.positive"), pos, False),
        (ui("riven.ranges.spliced_stats_positive"), spliced, False),
        (ui("riven.ranges.negative"), neg, True),
    ):
        # 负面段只出「带负词条槽」的组合（3+ / 2+ 整列都会是「—」，留着只是噪声）
        sec = [c for c in cols if c[1] > 0] if is_neg else list(cols)
        if not sec or not sids:
            continue
        rows = []
        for sid in sids:
            lo, _hi = RA.stat_range(
                sid,
                cls,
                disp,
                sec[0][0],
                sec[0][1],
                negative=is_neg,
                stat_multipliers=stat_multipliers,
            )
            if lo is None:
                continue
            # 未确认的物理词条：名字照普通色，只把「?」压暗（⟦n⟧ = INK_DIM）
            zh = _stat_name(sid, cls) + (
                "⟦n⟧?⟦/n⟧" if sid in (neg_unc if is_neg else unconfirmed) else ""
            )
            rows.append([zh] + [_cell(sid, c, negative=is_neg) for c in sec])
        if not rows:
            continue
        # 名字列配色：普通词条 INK（w）、融合词条 VIOLET（v）—— 渲染层据此包显式染段
        _name_span = "v" if sids is spliced else "w"
        payload = {
            "cols": [_combo_label(c) for c in sec],
            "spans": [_RIVEN_COMBO_SPAN.get(c, "") for c in sec],
            "name_span": _name_span,
            "primary": sec.index(combo) if combo in sec else 0,
            "rows": rows,
            "text_hint": (
                ui("riven.ranges.other_combos_rivenranges", weapon=weapon)
                + " / ".join(v for k, v in _RIVEN_COMBO_HINT.items() if k != combo)
            ),
        }
        _title_txt = f"⟦v⟧{label}⟦/v⟧" if _name_span == "v" else label
        lines.append(
            (
                ui("riven.ranges.group_single", label=_title_txt, count=len(rows))
                if len(rows) == 1
                else ui("riven.ranges.group_multiple", label=_title_txt, count=len(rows))
            )
        )
        lines.append("§RANGES" + json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    if not lines:
        lines.append(ui("riven.ranges.reason_no_stats_can_be_listed_for"))

    if only:
        lines.append(ui("riven.ranges.filtered_to_the_stat_s_you_named", count=len(only)))
    if dropped:
        lines.append(
            ui(
                "riven.ranges.this_weapon_cannot_roll_these_stats_omitted",
                stats=ui("common.list_separator").join(dropped),
            )
        )
    if spliced:
        lines.append(
            ui("riven.ranges.a_riven_can_have_at_most_1", splicer=riven_splicer_name("融合器"))
        )
    shown_unc = (unconfirmed & (set(pos) | set(spliced))) | (neg_unc & set(neg))
    _unseen = set((survey or {}).get("unseen") or ()) & shown_unc
    if shown_unc - _unseen:
        lines.append(ui("riven.ranges.physical_damage_stats_marked_have_limited_evidence"))
    if _unseen:
        # 缺少挂单样本的词条仍列出，以问号和样本时间标示。
        _names = " / ".join(_stat_name(x, cls) for x in sorted(_unseen))
        lines.append(
            ui(
                "riven.ranges.stats_marked_not_seen_in_the_warframe",
                stats=_names,
                sample_count=survey.get("n") or "?",
                survey_time=(survey.get("surveyed") or ui("riven.ranges.unknown_survey_time")),
            )
        )
    # 图例（一行，替代原来的「切换组合」长句）：四种组合都在表里，不必再点名；
    # 每个组合名染各自组合色（与表头/数据格同一套字母）。
    lines.append(
        ui("riven.ranges.columns")
        + " / ".join(
            f"⟦{_RIVEN_COMBO_SPAN[c]}⟧{_combo_label(c)}⟦/{_RIVEN_COMBO_SPAN[c]}⟧" for c in cols
        )
        + ui("riven.ranges.max_rank_card_unified_disposition_random_factor", disp=disp)
    )
    return (
        ui("riven.ranges.riven_stat_ranges_detail", weapon=weapon, combo=_combo_label(combo)),
        lines,
    )


def fmt_riven_analysis(
    name: str,
    disposition: float,
    cls: str,
    stats_pos: list,
    stats_neg: list,
    *,
    verdict: str = "",
    warns: Optional[list] = None,
    infos: Optional[list] = None,
    counts: Optional[tuple] = None,
    hidden: int = 0,
    splice: Optional[dict] = None,
    price: Optional[dict] = None,
    splice_limit: Optional[int] = None,
    stat_multipliers: Optional[dict] = None,
) -> tuple[str, list[str]]:
    """紫卡分析：逐词条给出 DE 机制下的取值区间与卷度。

    区间 = wiki「Riven Mods」页公式：基值 × 倾向 × 词条数系数 × 随机 ±10%。
    距中 = (数值-区间中值)/中值，正为高卷、负为低卷；负词条按幅度比较
    （幅度越接近上限=负得越多=对武器越友好）。

    排版（2026-10-11 卡片改版）：卡首 KV「武器 / 判定」→ ⚠ 警示（需要用户行动的判定）→
    「词条｜区间｜距中｜区间位」表（▲ 正词条青绿 / ▼ 负词条红）→ 注脚 ≤3 行。
    ``verdict`` 是短结论（空 = 数值与本体倾向无冲突，不写「判定」行）；``warns`` 进 ⚠ 警示；
    ``infos`` 合并成一条注脚。
    ``counts`` = (正, 负) 词条数（决定系数；None = 按 stats 条数）；``hidden`` = 融合未选定的
    「？？？」词条数（2026-10-24）：只计入词条数、单列一行不给区间。
    ``splice`` = 后端 ``Reply.riven_splice``（融合建议，前端只排版不重算）；``price`` = 同词条
    一口价参考（``None`` = 未查询，整段不出）。两段都排在词条表之后、注脚之前。
    ``splice_limit`` = 融合建议本页最多列几条（``None`` = 全列）；超出部分由
    ``fmt_riven_splice_more`` 出续页，本页注脚写明「其余 N 条见续页」。
    """
    from .. import riven_analysis as RA

    def stat_name(sid):
        return _stat_name(sid, cls)

    if stat_multipliers:
        infos = list(infos or []) + [
            ui("riven.analysis.weapon_mechanics")
            + ui("common.list_separator").join(
                f"{stat_name(sid)} ×{factor:g}" for sid, factor in stat_multipliers.items()
            )
            + ui("riven.analysis.ranges_use_the_card_multipliers_raw_readings")
        ]
    lines = [
        ui(
            "riven.analysis.weapon_disposition",
            name=name,
            disposition=f"{disposition:g}",
            dots=_disp_dots(disposition),
        )
    ]
    if verdict:
        lines.append(ui("riven.analysis.verdict", verdict=verdict))
    for w in warns or []:
        lines.append("※ ⚠ " + str(w).lstrip("⚠\ufe0f "))
    n_pos, n_neg = counts or (len(stats_pos), len(stats_neg))
    counts_label = ui("riven.analysis.stats_positive", positive=n_pos)
    if n_neg:
        counts_label += ui("riven.analysis.stats_negative", negative=n_neg)
    counts_label += (
        ui("riven.analysis.stats_hidden", hidden=hidden)
        if hidden
        else ")"
        if i18n.locale_spec().id == "en"
        else "）"
    )
    lines.append(counts_label)
    lines.append(ui("riven.analysis.stat_range_vs_mid_position"))
    for sid0, v in stats_pos:
        sid = RA.stat_id_for_class(sid0, cls)
        lo, hi = RA.stat_range(
            sid, cls, disposition, n_pos, n_neg, stat_multipliers=stat_multipliers
        )
        # ★ 2026-10-02：反转词条（后坐力）**保留卡面符号**显示 —— 卡面
        #   「-20% 后坐力」是正面效果，就写「-20% 后坐（卡面-号·正面）」；
        #   其余正词条照旧 +（显示符号必须与卡面一致，极性用标注传达）。
        _inv = RA.is_inverted(sid)
        _head = (
            f"▲{stat_name(sid)} -{RA.fmt_value(sid, v)}" + ui("riven.analysis.card_shows_positive")
            if _inv
            else f"▲{stat_name(sid)} +{RA.fmt_value(sid, v)}"
        )
        if lo is None:
            lines.append(ui("riven.analysis.no_official_base_value_not_on_the", stat_value=_head))
            continue
        dev = RA.deviation_pct(v, lo, hi)
        pos_pct = RA.range_position(v, lo, hi)
        lines.append(
            "· " + "　".join([_head, _range_txt(RA, sid, lo, hi), f"{dev:+.1f}%", f"{pos_pct}%"])
        )
    for sid0, v in stats_neg:
        sid = RA.stat_id_for_class(sid0, cls)
        lo, hi = RA.stat_range(
            sid, cls, disposition, n_pos, n_neg, negative=True, stat_multipliers=stat_multipliers
        )
        # ★ 2026-10-02：反转词条在负词组里同样**保留卡面符号** —— 卡面
        #   「+95.4% 武器后坐力」是负面（增加后坐力），写「+95.4% 后坐
        #   （卡面+号·负面）」；区间仍按**负面档**系数计算（分组不变）。
        _inv = RA.is_inverted(sid)
        _head = (
            f"▼{stat_name(sid)} +{RA.fmt_value(sid, v)}" + ui("riven.analysis.card_shows_negative")
            if _inv
            else f"▼{stat_name(sid)} -{RA.fmt_value(sid, v)}"
        )
        if lo is None:
            lines.append(ui("riven.analysis.no_official_base_value_not_on_the", stat_value=_head))
            continue
        dev = RA.deviation_pct(v, lo, hi)
        position = f"{RA.range_position(v, lo, hi)}%"
        # 负词条的区间和数值在这里均为幅度。距中、区间位沿用同一方向。
        deviation = f"{dev:+.1f}%" if dev else "0.0%"
        lines.append("· " + "　".join([_head, _range_txt(RA, sid, lo, hi), deviation, position]))
    for _ in range(hidden):
        lines.append(ui("riven.analysis.unrevealed_analyzed_after_splicing"))
    notes = []
    if splice:
        lines += _riven_splice_lines(RA, splice, cls, notes, limit=splice_limit)
    if price is not None:
        lines += _riven_price_lines(price, cls, notes)
    if infos:
        lines.append(
            "※ "
            + ui("common.detail_separator").join(
                str(x)[1:-1] if str(x).startswith("（") and str(x).endswith("）") else str(x)
                for x in infos
            )
        )
    if hidden:
        lines.append(ui("riven.analysis.stats_have_unknown_polarity_and_only_count"))
    # 注脚压到每类一行（手机上整段注释曾占 5–6 行）；详细机制在「紫卡融合」卡与帮助里
    lines.append(ui("riven.analysis.positive_vs_mid_high_roll_for_negative"))
    lines += notes
    return ui("riven.analysis.riven_analysis"), lines
