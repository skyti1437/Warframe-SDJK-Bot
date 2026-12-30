"""紫卡词条拼接与分页。"""

from __future__ import annotations

from typing import Optional

from .. import i18n
from ..game_terms import game_label, language_term
from ..ui_messages import ui

from .riven_stats import _riven_range_text, _riven_stat_en, _stat_name, _tc_riven_stat_name


# 融合建议阻断原因 → 卡面短句（键与 RA.splice_preview 的 reasons 一致）
_SPLICE_REASONS = frozenset(
    {
        "hidden_stats",
        "incomplete_stats",
        "legacy_values",
        "non_current_disposition",
        "unknown_weapon_class",
        "unverified_values",
        "unverified_weapon_traits",
        "duplicate_stat",
        "unknown_stat",
        "out_of_range",
        "invalid_value",
        "stat_not_allowed",
        "counts_mismatch",
        "invalid_counts",
        "pool_unavailable",
        "missing_base",
        "unsupported_class",
        "no_matching_recipe",
        "invalid_stats",
        "invalid_disposition",
    }
)

# 融合建议首屏最多列几条（直接可融合在前）；其余进续页，不用通用配方表代替当前卡的预测
SPLICE_FIRST_ROWS = 6


def _game_stat_text(zh, en, sid):
    if i18n.uses_tc_pack():
        return _tc_riven_stat_name(sid)
    return en if i18n.is_en() else zh


def _splice_value(RA, sid: str, v: float) -> str:
    """融合结果数值：派系是增伤百分数，按净倍率显示（与词条区间同一口径）。"""
    if sid.startswith("damage_vs_"):
        return f"×{1 + v / 100:.2f}"
    return "+" + RA.fmt_value(sid, round(v + 1e-9, 1))  # 单位 / 数字与语言无关


def _splice_num(v: float) -> str:
    """距中数字：1 位小数，整数不写「.0」（后端 5 ⇒「+5%」），−0 归 0。"""
    v = round(v, 1) + 0.0
    return f"{v:.1f}".rstrip("0").rstrip(".") if v % 1 else f"{v:.0f}"


def _splice_dev(v: float) -> str:
    return ("+" if round(v, 1) >= 0 else "") + _splice_num(v)


def _splice_rows(RA, splice: dict, cls: str) -> list[tuple[str, str]]:
    """当前卡融合预测 → [(表格行, 消耗续行)]；**每种融合结果只留数值最高的方案**。

    四列与上方词条表同构：融合词条 + 数值｜理论区间｜距中｜区间位。
    · 直接融合：「约 +101.2%」，距中 / 区间位读后端点估计 ``deviation_pct`` / ``position_pct``；
    · 差一条：「+253.1%起」，距中 / 区间位写后端给的条件上下界（点估计是 null，不当 0）；
    · 续行「消耗 ▲基伤、缺多重（正负皆可）」——单独一行，手机上不挤成第五列。
    距中 +5% 与区间位 75% 是两个量（同上方词条表），都只读后端字段，前端不重算。

    去重（同一 ``output``）：比后端原始数值——直接融合用 ``value``，差一条用「起」对应的
    ``value_min``（不用理论上限 ``value_max``）。最高值并列时优先直接融合；同类并列且四列显示
    完全相同则把消耗用「或」合并，否则只留第一条。所选行的数值 / 距中 / 区间位 / 缺项都取自
    同一个方案。顺序：直接融合在前，再按「起」值降序。
    """
    cands = []
    for i, r in enumerate(list(splice.get("direct") or []) + list(splice.get("missing_one") or [])):
        pred = r.get("prediction") or {}
        out = r.get("output", "")
        conditional = bool(r.get("missing")) or pred.get("value") is None
        score = pred.get("value_min") if conditional else pred.get("value")
        cands.append(
            dict(
                out=out,
                conditional=conditional,
                score=float("-inf") if score is None else score,
                cells=_splice_cells(RA, r, pred, out, cls, conditional),
                present=ui("common.list_separator").join(
                    ("▼" if p.get("negative") else "▲") + _stat_name(p.get("stat_id", ""), cls)
                    for p in r.get("present") or []
                ),
                lack=ui("common.list_separator").join(
                    _stat_name(x, cls) for x in r.get("missing") or []
                ),
                pol=_splice_pol(r.get("missing_polarities")) if r.get("missing") else "",
                order=i,
            )
        )
    best: dict[str, list[dict]] = {}
    for c in cands:
        group = best.setdefault(c["out"], [])
        if not group:
            group.append(c)
            continue
        top = group[0]
        rank = (c["score"], not c["conditional"])
        top_rank = (top["score"], not top["conditional"])
        if abs(c["score"] - top["score"]) < 1e-9:
            rank, top_rank = (0, rank[1]), (0, top_rank[1])
        if rank > top_rank:
            best[c["out"]] = [c]
        elif rank == top_rank and c["cells"] == top["cells"]:
            group.append(c)  # 同值同显示：消耗合并成「或」
    picked = sorted(
        best.values(), key=lambda g: (g[0]["conditional"], -g[0]["score"], g[0]["order"])
    )
    rows = []
    for group in picked:
        rows.append(
            ("· " + "　".join(group[0]["cells"]), ui("riven.splice.uses") + _splice_used(group))
        )
    return rows


def _splice_pol(pols) -> str:
    pols = set(pols or [])
    if pols >= {"positive", "negative"}:
        return ui("riven.splice.either_polarity")
    return (
        ui("riven.splice.needs_negative")
        if "negative" in pols
        else ui("riven.splice.needs_positive")
    )


def _splice_used(group: list[dict]) -> str:
    """消耗续行；并列方案用「或」：保留同一条、缺项正负说明相同时只合并缺项（缺变焦或多重）。"""

    def one(c: dict, lack: str) -> str:
        if not lack:
            return c["present"]
        return (c["present"] + ui("common.list_separator") if c["present"] else "") + ui(
            "riven.splice.missing", lack=lack, direction=c["pol"]
        )

    head = group[0]
    if len(group) > 1 and all(
        c["lack"] and c["present"] == head["present"] and c["pol"] == head["pol"] for c in group
    ):
        return one(head, ui("riven.splice.or").join(dict.fromkeys(c["lack"] for c in group)))
    return ui("subscription.rule.or").join(dict.fromkeys(one(c, c["lack"]) for c in group))


def _splice_cells(RA, r: dict, pred: dict, out: str, cls: str, conditional: bool) -> list[str]:
    """一条方案的四列显示（融合词条 + 数值｜理论区间｜距中｜区间位）。"""
    rng = _riven_range_text(
        RA, out, pred.get("range_min", 0), pred.get("range_max", 0), negative=False
    )
    # 融合词条用卡面全称（短名「异常伤」「弱点暴」不好认；消耗沿用上方词条表的短名）
    out_zh = (
        _splice_damage_name("melee" if cls == "melee" else "gun")
        if out == "melee_damage"
        else _splice_full(out, cls) or _stat_name(out, cls)
    )
    head = f"⟦v⟧{out_zh}⟦/v⟧ "
    # 点估计（value / deviation_pct / position_pct）只有直接融合才有；缺字段写「—」，不当 0
    if conditional:
        v_lo = pred.get("value_min")
        head += (
            "—"
            if v_lo is None
            else ui("riven.splice.from_amount", amount=_splice_value(RA, out, v_lo))
        )
        d_lo, d_hi = pred.get("deviation_min_pct"), pred.get("deviation_max_pct")
        p_lo, p_hi = pred.get("position_min_pct"), pred.get("position_max_pct")
        if d_lo is None or d_hi is None:
            dev = "—"
        elif round(d_lo, 1) >= 0:
            # 同号只在前面写一次（同理论区间「+91.1~111.4%」）；下界为负时两头都带号
            dev = f"+{_splice_num(d_lo)}~{_splice_num(d_hi)}%"
        else:
            dev = f"{_splice_dev(d_lo)}~{_splice_dev(d_hi)}%"
        pos = "—" if p_lo is None or p_hi is None else f"{round(p_lo)}~{round(p_hi)}%"
    else:
        head += ui("riven.splice.approximate_prefix") + _splice_value(RA, out, pred["value"])
        d, pp = pred.get("deviation_pct"), pred.get("position_pct")
        dev = "—" if d is None else _splice_dev(d) + "%"
        pos = "—" if pp is None else f"{round(pp)}%"  # 与上方词条表同为整数
    return [head, rng, dev, pos]


def _riven_splice_lines(
    RA, splice: dict, cls: str, notes: list, *, limit: Optional[int] = None
) -> list[str]:
    """「◆ 融合建议」段：消费 ``RA.splice_preview`` 的结果，不重算任何数值。

    ``limit`` = 本页最多列几条，其余由 ``fmt_riven_splice_more`` 出续页。
    阻断状态只给一句原因，不列配方。
    """
    status = splice.get("status")
    if status == "already_spliced":
        names = ui("common.list_separator").join(
            _stat_name(s, cls) for s in splice.get("existing_spliced") or []
        )
        return [
            (
                ui("riven.splice.already_spliced_named", names=names)
                if names
                else ui("riven.splice.already_spliced")
            )
        ]
    if status != "ready":
        why = [
            ui(f"riven.splice.reason_{reason}")
            for reason in splice.get("reasons") or []
            if reason in _SPLICE_REASONS
        ]
        why = ui("common.list_separator").join(w for w in why if w) or ui(
            "riven.splice.insufficient_conditions"
        )
        return [ui("riven.splice.splice_suggestions_not_assessed", why=why)]
    rows = _splice_rows(RA, splice, cls)
    if not rows:
        return [ui("riven.splice.splice_suggestions_current_stats_form_no_recipe")]
    shown = rows if limit is None else rows[:limit]
    title = (
        ui("riven.splice.splice_suggestions_projected")
        if len(shown) == len(rows)
        else ui("riven.splice.splice_suggestions_projected_total", count=len(rows))
    )
    out_lines = [title, ui("riven.splice.header")]
    for row, used in shown:
        out_lines += [row, used]
    if len(shown) < len(rows):
        notes.append(
            ui(
                "riven.splice.more_splice_suggestions_on_the_next_page",
                remaining=len(rows) - len(shown),
            )
        )
    notes.append(ui("riven.splice.note"))
    return out_lines


def fmt_riven_splice_more(
    name: str, cls: str, splice: Optional[dict], *, skip: int = SPLICE_FIRST_ROWS
) -> Optional[tuple[str, list[str]]]:
    """融合建议续页：首屏之后的**当前卡**剩余预测（同一组数值、缺项与条件上下界）。

    没有剩余（或不是 ready）时返回 ``None``。续页单独带武器行，转发 / 单看时也知道是哪张卡。
    """
    from .. import riven_analysis as RA

    if not splice or splice.get("status") != "ready":
        return None
    rows = _splice_rows(RA, splice, cls)
    if len(rows) <= skip:
        return None
    lines = [
        ui("riven.splice.weapon", name=name),
        ui("riven.splice.splice_suggestions_projected_of", start=skip + 1, total=len(rows)),
        ui("riven.splice.header"),
    ]
    for row, used in rows[skip:]:
        lines += [row, used]
    lines.append(ui("riven.splice.note"))
    return (ui("riven.splice.riven_analysis_splice_suggestions_cont"), lines)


def _riven_price_lines(price: dict, cls: str, notes: list) -> list[str]:
    """「◆ 同词条挂单」段：warframe.market 当前一口价（非成交价）。

    ``price`` 键：low / online_low / median / sample_count（同 ``riven_buyout_summary``）、
    pos / neg（完整匹配词条 id）、match_mode（正负名称与条数全同）、error（查询失败）。
    """
    cond = " ".join(
        [f"▲{_stat_name(s, cls)}" for s in price.get("pos") or []]
        + [f"▼{_stat_name(s, cls)}" for s in price.get("neg") or []]
    )

    if price.get("error"):
        return [
            ui("riven.analysis.same_stat_listings_warframe_market_is_unreachable"),
            ui("riven.analysis.matched_stats", cond=cond),
        ]

    def _p(v):
        return f"{v:g}p" if v is not None else "—"

    out = [
        ui("riven.analysis.same_stat_listings_buyout"),
        ui("riven.analysis.matched_stats_lowest_lowest_online_median"),
    ]
    n = price.get("sample_count") or 0
    if n:
        out.append(
            f"· {cond}　{_p(price.get('low'))}　{_p(price.get('online_low'))}"
            f"　{_p(price.get('median'))}" + ui("riven.analysis.listings", n=n)
        )
    else:
        out.append(ui("riven.analysis.no_exact_same_stat_samples_found_this", cond=cond))
    notes.append(ui("riven.analysis.same_stat_listings_positive_negative_stat_names"))
    return out


_SPLICE_CLASS_ZH = {
    "rifle": "步枪",
    "shotgun": "霰弹枪",
    "pistol": "手枪",
    "archgun": "空战",
    "melee": "近战",
}

# 「紫卡融合」卡用**卡面全称**（官方国际服简中模板，取自游戏数据包 Upgrade 模板；2026-10-25
# 用户：短名「基伤」把枪的「伤害」与近战的「近战伤害」混成一个，看着像漏了「近战伤害」）。
_SPLICE_FULL_ZH = {
    "status_chance": "触发几率",
    "crit_chance": "暴击几率",
    "zoom": "变焦",
    "multishot": "多重射击",
    "magazine_capacity": "弹匣容量",
    "reload_speed": "装填速度",
    "recoil": "武器后坐力",
    "ammo_max": "弹药最大值",
    "toxin_damage": "毒素伤害",
    "heat_damage": "火焰伤害",
    "cold_damage": "冰冻伤害",
    "electric_damage": "电击伤害",
    "damage_vs_grineer": "对 Grineer 的伤害",
    "damage_vs_corpus": "对 Corpus 的伤害",
    "damage_vs_infested": "对 Infested 的伤害",
    "heavy_attack_efficiency": "重击效率",
    "extra_combo_count": "额外连击数几率",
    "combo_duration": "连击持续时间",
    "attack_speed": "攻击速度",
    "range": "攻击范围",
    "gas_damage": "毒气伤害",
    "corrosive_damage": "腐蚀伤害",
    "viral_damage": "病毒伤害",
    "radiation_damage": "辐射伤害",
    "blast_damage": "爆炸伤害",
    "magnetic_damage": "磁力伤害",
    "damage_vs_orokin": "对奥罗金的伤害",
    "damage_vs_scaldra": "对炽蛇军的伤害",
    "damage_vs_techrot": "对科腐者的伤害",
    "status_damage": "异常状态伤害",
    "ammo_efficiency": "弹药效率",
    "reload_holstered": "收起武器时弹匣每秒自动装填",
    "weakpoint_crit_chance": "弱点暴击几率",
    "weakpoint_damage": "弱点伤害",
    "melee_heavy_attack_damage": "在重击时的近战伤害",
    "melee_heavy_attack_charge": "重击准备速度",
    "melee_parry_angle": "招架角度",
    "melee_slam_damage": "震地攻击伤害",
}

# 「伤害」是同一个词条 id：枪械卡面写「伤害」、近战写「近战伤害」
_SPLICE_DAMAGE_ZH = {"gun": "伤害", "melee": "近战伤害", "any": "伤害 / 近战伤害"}

_SPLICE_DAMAGE_EN = {"gun": "Damage", "melee": "Melee Damage", "any": "Damage / Melee Damage"}


def _splice_damage_name(kind: str) -> str:
    if i18n.uses_tc_pack():
        if kind == "any":
            return " / ".join(_splice_damage_name(k) for k in ("gun", "melee"))
        return _tc_riven_stat_name("melee_damage", "melee" if kind == "melee" else "")
    return (_SPLICE_DAMAGE_EN if i18n.is_en() else _SPLICE_DAMAGE_ZH)[kind]


def tc_riven_stat_aliases() -> dict[str, str]:
    """反查固定词源，歧义词只在原有规范中解析。"""
    from ..parser import RIVEN_STAT_ZH

    matches = {}
    for sid in RIVEN_STAT_ZH:
        for category in ("", "melee") if sid == "melee_damage" else ("",):
            name = _tc_riven_stat_name(sid, category, locale="tc", missing="")
            if name:
                matches.setdefault(name, set()).add(sid)
    return {name: next(iter(ids)) for name, ids in matches.items() if len(ids) == 1}


_SPLICE_CLASS_KEYS = {
    "rifle": "RifleCategoryName",
    "shotgun": "ShotgunCategoryName",
    "pistol": "PistolCategoryName",
    "archgun": "ArchwingGun",
    "melee": "MeleeCategoryName",
}


def splice_class_name(cls, *, locale=None):
    key = _SPLICE_CLASS_KEYS.get(cls)
    if locale == "tc" or i18n.uses_tc_pack():
        if key:
            return language_term(f"/Lotus/Language/Items/{key}", locale).text
        return ui("term.missing", locale)
    return cls.capitalize() if i18n.is_en() else _SPLICE_CLASS_ZH.get(cls, cls)


def tc_splice_class(token):
    for cls, key in _SPLICE_CLASS_KEYS.items():
        result = language_term(f"/Lotus/Language/Items/{key}", "tc")
        if result.resolved_locale == "tc" and token.casefold() == result.text.casefold():
            return cls
    return None


def riven_splicer_name(zh="Riven Splicer"):
    return game_label("/Lotus/Language/Iceblade/RivenSplicer", zh, "Riven Splicer")


def _splice_full(sid: str, cls: str = "") -> str:
    """融合词条的卡面全称：中文取 _SPLICE_FULL_ZH（没有返回空串），英文取游戏内英文名。"""
    if cls and sid in {"fire_rate", "attack_speed"}:
        return _stat_name(sid, cls)
    if i18n.uses_tc_pack():
        return _tc_riven_stat_name(sid, cls)
    if i18n.is_en():
        return _riven_stat_en(sid, sid)
    return _SPLICE_FULL_ZH.get(sid, "")


def fmt_riven_splice(
    recipes: list, *, scope: str = "", stat_zh: str = "", cls: Optional[str] = None
) -> tuple[str, list[str]]:
    """「紫卡融合 / 紫卡拼接」：Riven Splicer 每个融合词条由哪两条原词条拼成（2026-10-24）。

    三段：通用（所有武器）/ 枪械 / 近战；表三列「融合词条　原词条一　原词条二」。融合词条名
    染紫 ``⟦v⟧``（与「词条范围」融合段同色），原词条名包 ``⟦w⟧``（绕开元素语义词表单独染色）。
    ``scope`` = 已按武器 / 武器类过滤时的说明；``stat_zh`` = 已按词条过滤时的词条名；
    ``cls`` = 已按武器类过滤时的类别（决定通用段「伤害」写成「伤害」还是「近战伤害」）。
    """
    from ..parser import RIVEN_STAT_ZH

    def zh(sid: str, kind: str) -> str:
        if sid == "melee_damage":
            if cls:
                kind = "melee" if cls == "melee" else "gun"
            return _splice_damage_name(kind)
        return _splice_full(sid, cls or "") or RIVEN_STAT_ZH.get(sid, sid)

    groups = (
        (
            ui("riven.splice.universal_all_weapons"),
            "any",
            lambda r: "melee" in r[3] and "rifle" in r[3],
        ),
        (
            ui(
                "riven.splice.guns",
                classes=" / ".join(
                    splice_class_name(cls) for cls in ("rifle", "shotgun", "pistol", "archgun")
                )
                if i18n.uses_tc_pack()
                else (
                    "Rifle / Shotgun / Pistol / Archgun"
                    if i18n.is_en()
                    else "步枪 / 霰弹枪 / 手枪 / 空战"
                ),
            ),
            "gun",
            lambda r: "melee" not in r[3],
        ),
        (splice_class_name("melee"), "melee", lambda r: r[3] == ("melee",)),
    )
    lines: list[str] = []
    if scope:
        lines.append(ui("riven.splice.applies_to", scope=scope))
    for label, kind, pick in groups:
        rows = [r for r in recipes if pick(r)]
        if not rows:
            continue
        lines.append(
            ui("riven.splice.recipe_group_count", label=label, count=len({r[2] for r in rows}))
        )
        lines.append(ui("riven.splice.spliced_stat_stat_1_stat_2"))
        for a, b, out, _cls in rows:
            lines.append(f"· ⟦v⟧{zh(out, kind)}⟦/v⟧　⟦w⟧{zh(a, kind)}⟦/w⟧　⟦w⟧{zh(b, kind)}⟦/w⟧")
    if not lines or (scope and len(lines) == 1):
        lines.append(
            (
                ui("riven.splice.no_recipe_stat", stat=stat_zh)
                if stat_zh
                else ui("riven.splice.no_recipe")
            )
        )
    if any(r[2] == "reload_holstered" for r in recipes):
        lines.append(
            ui(
                "riven.splice.weapons_cannot_splice_it",
                stat=_game_stat_text(
                    "收起武器时弹匣每秒自动装填",
                    "Magazine Reloaded/s when Holstered",
                    "reload_holstered",
                ),
                archgun=splice_class_name("archgun"),
            )
        )
    lines.append(ui("riven.splice.both_source_stats_are_consumed_the_spliced"))
    lines.append(ui("riven.splice.the_spliced_stat_inherits_the_higher_random"))
    lines.append(
        ui(
            "riven.splice.source_english_wiki_riven_mods_splicing",
            splicer=riven_splicer_name("融合器"),
        )
    )
    title = (
        ui("riven.splice.recipe_title_stat", stat=stat_zh)
        if stat_zh
        else ui("riven.splice.recipe_title")
    )
    return (title, lines)
