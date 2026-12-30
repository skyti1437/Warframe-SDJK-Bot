# -*- coding: utf-8 -*-
"""紫卡域指令（D7 自 main.py 迁入）。

覆盖路由键 3 项：analysis / disposition / xh；模块级 _xh_element 随迁。
⚠ 已披露改写（本笔唯一非逐字点）：_h_riven_analysis 体内函数内相对导入
try 分支 from .core.* → from ..*（模块自插件根迁入 core 包，相对基准
随之调整，导入目标不变）；except 兜底与注释逐字保留。
子包纪律：不 import astrbot（事件对象鸭子类型）。
"""

from __future__ import annotations

import asyncio
import json
import math
import re
import sys
import time
import unicodedata
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Optional

from .. import (
    damage_engine,
    matching,
    paths,
    portable_riven,
    riven_modes,
    riven_quotes,
    riven_rating,
    riven_sale,
)
from .. import damage_calc as dc
from .. import formatters as fmt
from .. import riven_analysis as RA
from ..api_client import _KITGUN_CHAMBER_ZH, WarframeAPIError, fuzzy_hits, public_error_text
from .. import i18n
from ..game_terms import game_label, tc_query_english, term
from ..i18n import current_lang, is_en, uses_tc_pack
from ..logging_compat import logger
from ..card_document import CardPage, CardSemantics
from ..request_queue import QueueUnavailable
from ..ui_messages import ui
from ..parser import RIVEN_STAT_ZH, tc_filter_tokens
from .base import Action, Reply, err_card
from .market import _disp_name, _listing_reply
from .vision import (
    _ImageRejected,
    _vision_request,
    _vision_slot,
)

# 「词条范围」组合写法的归一：全角数字 / 加号走 NFKC，U+2212 减号另补一刀
_COMBO_TRANS = str.maketrans({"−": "-", "－": "-"})
_TC_NEGATIVE_MARK = "負"
# 「看着像组合」但不认识（如 4+ / 5+1-）：**不静默落进武器名**，给一句提示
_COMBO_LIKE_RE = re.compile(r"^\d+\+(?:\d+)?(?:-|负)?$")
_TRAIT_ROLLS = {"3+1": "3+1-", "3+1-": "3+1-", "2+1": "2+1-", "2+1-": "2+1-"}

# 行情是附加信息；家族解析与单次完整词条查询共用一个前台预算。
RIVEN_ANALYSIS_PRICE_BUDGET_S = 3.0
RIVEN_ANALYSIS_PRICE_REQUEST_TIMEOUT_S = 1.5


def _analysis_example():
    if uses_tc_pack():
        if command := i18n.tc_commands().get("analysis"):
            return command.examples[0].partition(" ")[2].removesuffix(" -tc")
        weapon = matching.riven_tc_names().get("Rubico Prime", "Rubico Prime")
        return f"{weapon} {fmt._stat_name('crit_damage')}120 {fmt._stat_name('multishot')}100 -{fmt._stat_name('zoom')}36"
    if is_en():
        return "Ohma CriticalDamage82.8 Range1.6 -Heat45.8"
    return "欧玛 暴伤82.8 范围1.6 攻速45.8 负滑暴81.3"


def _analysis_stat_hint(sid):
    if uses_tc_pack():
        return fmt._stat_name(sid)
    return fmt._stat_name(sid).replace(" ", "") if is_en() else RIVEN_STAT_ZH.get(sid, sid)


def _riven_name(row):
    if uses_tc_pack():
        return riven_rating.weapon_label(row)
    if is_en():
        return row.get("en") or row.get("zh")
    return row.get("zh") or row.get("en")


def _tc_weapon_hint(raw, positive, negative):
    """完整官繁名仅差一字时，以随包类别和完整卡面数值提出待确认候选。"""
    if not RA.count_candidates(len(positive), len(negative)) or matching.riven_tc_ids(raw):
        return ""
    raw_key = matching.normalize(raw)
    if len(raw_key) < 2 or not re.search(r"[\u3400-\u9fff]", raw_key):
        return ""
    near = []
    for english, name in matching.riven_tc_names().items():
        key = matching.normalize(name)
        if len(key) == len(raw_key) and sum(a != b for a, b in zip(key, raw_key)) == 1:
            near.append((english, name))
    if not near or riven_rating.card_weapon_name(raw):
        return ""
    table = paths.load_table("dispositions_rivenmirror.json", root=paths.PKG_DATA)
    entries = paths.table_section(table, "entries")
    hints = []
    for english, name in near:
        record = entries.get(english) or {}
        rtype, group = record.get("riven_type"), record.get("group")
        if english.casefold() in _KITGUN_CHAMBER_ZH:
            rtype = "kitgun"
        if RA.class_estimated(rtype, group):
            continue
        cls = RA.kitgun_mode_class(english, RA.weapon_class(rtype, group), rtype)
        if RA.observed_stats_fit(positive, negative, cls, english):
            hints.append(f"{name} ({english})")
    return (
        ui(
            "riven.ocr.possible_weapon",
            candidates=ui("common.list_separator").join(hints),
            count=len(positive) + len(negative),
            disposition=f"{RA.UNIFIED_DISPOSITION:g}",
        )
        if hints
        else ""
    )


def _typed_card_stat(text, exact):
    """校验手抄卡面的带符号或倍率词条，保留其卡面极性语义。"""
    from .vision import VisionCommands

    pair = VisionCommands._signed_stat_line(unicodedata.normalize("NFKC", text))
    if not pair or not (sid := exact(pair[0])):
        return None
    try:
        value, multiplier = VisionCommands._stat_decimal(pair[1], sid)
    except ValueError:
        return None
    if multiplier:
        magnitude, negative = RA.faction_mult_to_mag(float(value))
    else:
        magnitude, negative = float(abs(value)), (value < 0) != RA.is_inverted(sid)
    return sid, magnitude, negative or RA.is_negative_only(sid)


def _riven_stat_input(token, lookup):
    from ..parser import tc_filter

    return (
        lookup.get(token)
        or lookup.get(token.casefold())
        or (
            tc_filter("wr", "stat", token) or fmt.tc_riven_stat_aliases().get(token)
            if i18n.tc_commands()
            else None
        )
    )


@paths.table_index("dispositions_rivenmirror.json", "de/riven_families.json")
def _multiword_riven_names(table, _families):
    by_size = {}
    names = set()
    for source in (matching.riven_tc_names(), riven_modes.labels_tc()):
        for en, tc in source.items():
            names.update((en, tc))
    for en, row in paths.table_section(table, "entries").items():
        names.add(en)
        if isinstance(row, dict) and row.get("zh"):
            names.add(row["zh"])
    for name in names:
        words = tuple(unicodedata.normalize("NFKC", name).casefold().split())
        if len(words) > 1:
            by_size.setdefault(len(words), set()).add(words)
    return sorted(by_size.items(), reverse=True)


def _riven_filter_tokens(tokens):
    """先合并完整武器名，防止衝擊、Rifle 等名字片段被当成筛选条件。"""
    words = tuple(unicodedata.normalize("NFKC", t).casefold() for t in tokens)
    by_size = _multiword_riven_names()
    i = 0
    while i < len(words):
        size = next((n for n, names in by_size if words[i : i + n] in names), 1)
        yield " ".join(tokens[i : i + size])
        i += size


def _riven_query_name(name):
    ids = riven_modes.names_for_query(name)
    if ids:
        return ids[0] if len(ids) == 1 else name
    return tc_query_english(name)


def _riven_combo_token(token):
    folded = _fold_combo(token)
    for mark in tc_filter_tokens("wr", "neg_mark"):
        if folded.endswith(mark):
            return folded.removesuffix(mark) + "负"
    return folded


def _fold_combo(t: str) -> str:
    """组合写法归一：全角 → 半角（NFKC），减号统一成 ASCII ``-``。"""
    return unicodedata.normalize("NFKC", t or "").translate(_COMBO_TRANS)


def _target_argument(tokens, index):
    raw = _fold_combo(tokens[index]).lower()
    if raw in {"对", "vs"} and index + 1 < len(tokens):
        start = index + 1
        for end in range(min(len(tokens), start + 3), start, -1):
            name = " ".join(tokens[start:end])
            enemy = dc.find_enemy_exact(name)
            if enemy is None and end == start + 1 and name.lower() not in dc.FACTION_ALIASES:
                enemy = dc.find_enemy(name)
            if enemy is not None:
                return {"enemy": enemy, "faction": enemy["faction"]}, end
        faction = dc.FACTION_ALIASES.get(tokens[start].lower())
        if faction is not None:
            return {"enemy": None, "faction": faction}, start + 1
        raise riven_rating.CardError(ui("riven.recommend.check_the_enemy_name"))
    if option := dc.target_option(raw):
        if raw in dc._STANDARD_TARGET_WORDS:
            option.pop("headshot")
        return option, index + 1
    if raw.startswith(("弱点", "weak")):
        try:
            option, end = damage_engine.weakpoint_target_option(
                [_fold_combo(token).lower() for token in tokens[index : index + 3]]
            )
        except damage_engine.EngineError as exc:
            message = ui("riven.recommend.weakpoint_input") if uses_tc_pack() else str(exc)
            raise riven_rating.CardError(message) from exc
        if option:
            return option, index + end
    if faction := dc.FACTION_ALIASES.get(raw):
        return {"enemy": None, "faction": faction}, index + 1
    if match := re.fullmatch(r"(?:开火|fire)(\d+(?:\.\d+)?)(?:秒|s)?", raw):
        seconds = min(dc.FIRE_SECONDS_MAX, max(dc.FIRE_SECONDS_MIN, float(match[1])))
        return {"fire_seconds": seconds}, index + 1
    return {}, index + 1


def _card_parameters(tokens, *, target):
    mode = rank = polarity = None
    modes = riven_rating.MODES
    if i18n.tc_commands():
        modes = {
            **modes,
            **{
                token: mode
                for raw in tokens or ()
                if (token := _fold_combo(raw).lower()) and (mode := riven_rating.tc_mode(token))
            },
        }
    content, arcanes, combat = [], [], {}
    exilus = None
    tokens = list(tokens or ())
    if i18n.tc_commands():
        tokens = dc._tc_damage_arguments(tokens, "damage")
    folded = [_fold_combo(token).lower() for token in tokens]
    mode_tokens = {i for i, token in enumerate(folded) if token in modes}
    index = 0
    while index < len(tokens):
        if not content and mode_tokens:
            # 全名优先，例如 Catchmoon Primary 中的 Primary 属于武器名。
            end = next(
                (
                    end
                    for end in range(len(tokens), index + 1, -1)
                    if any(index <= i < end for i in mode_tokens)
                    and riven_rating.match_weapon(" ".join(tokens[index:end]))
                ),
                index,
            )
            if end != index:
                content.extend(tokens[index:end])
                index = end
                continue
        raw = tokens[index]
        token = folded[index]
        index += 1
        if token in {"赋能", "arcane"}:
            arcane, index = dc.read_ranked_equipment(tokens, index, arcane=True)
            if arcane is None:
                raise riven_rating.CardError(ui("riven.recommend.check_the_arcane_name"))
            if not dc.arcane_rank_valid(arcane):
                raise riven_rating.CardError(
                    ui("riven.recommend.arcane_rank_must_be_0", max_rank=arcane["max_rank"])
                )
            arcanes.append(arcane)
        elif token in {"扩展槽", "exilus"}:
            if exilus is not None:
                raise riven_rating.CardError(ui("riven.recommend.select_one_exilus_mod"))
            if index < len(tokens) and _fold_combo(tokens[index]).lower() in {"自动", "auto"}:
                exilus = {"mode": "auto"}
                index += 1
            else:
                exilus, index = dc.read_ranked_equipment(tokens, index, arcane=False)
                if exilus is None:
                    raise riven_rating.CardError(ui("riven.recommend.check_the_exilus_mod_name"))
        elif (selection := _target_argument(tokens, index - 1))[0]:
            dc.merge_target_options(target, selection[0])
            index = selection[1]
        elif option := dc.combat_option(token):
            key, value = option
            combat[key] = value
        elif token in modes:
            mode = modes[token]
        elif token.startswith(("等级", "rank=")):
            value = re.fullmatch(r"(?:等级=?|rank=)([0-8])", token)
            if not value:
                raise riven_rating.CardError(ui("riven.recommend.rank_must_be_0_8"))
            rank = int(value[1])
        elif token.startswith(("极性=", "polarity=")):
            polarity = riven_rating.POLARITIES.get(token.split("=", 1)[1])
            if polarity is None:
                raise riven_rating.CardError(ui("riven.recommend.use_madurai_vazarin_or_naramon"))
        else:
            content.append(raw)
    options = damage_engine.combat_replay_options(combat)
    if arcanes:
        options["arcanes"] = arcanes
    if exilus is not None:
        options["exilus"] = exilus
    return content, mode, rank, polarity, options


async def _card_equipment(host, port, options):
    if (
        not (options.keys() & {"arcanes", "exilus"})
        or options.get("exilus") == {"mode": "auto"}
        and "arcanes" not in options
    ):
        return options
    await host.damage_engine.ensure_portable(port)
    _, _, equipment = await damage_engine._portable_catalog(host.damage_engine, port)
    selected = dict(options)
    if arcanes := options.get("arcanes"):
        selected["arcanes"] = [
            damage_engine.catalog_equipment(arc, equipment["arcanes"], ui("rank.category_arcane"))
            for arc in arcanes
        ]
    if (exilus := options.get("exilus")) and exilus != {"mode": "auto"}:
        selected["exilus"] = damage_engine.catalog_equipment(
            exilus, equipment["utilityMods"], ui("riven.recommend.exilus_mod")
        )
    return selected


async def _recommendation_row(
    host,
    event,
    port,
    weapon,
    catalog,
    mode,
    target,
    options,
    *,
    traits=True,
    roll="3+1-",
    on_solve=None,
):
    _, scope, mode_scenario = portable_riven.recommendation_mode(
        weapon, catalog, mode, require_analysis=traits, prefer_cycle=not traits
    )
    equipment = await _card_equipment(host, port, options)
    benchmark = await portable_riven.benchmark_options(host, port, target)
    scenario = {**benchmark.pop("scenario", {}), **equipment.get("scenario", {}), **mode_scenario}
    options = {**equipment, **benchmark}
    if scenario:
        options["scenario"] = scenario
    options = portable_riven.weapon_benchmark_options(options, scope[0], target)
    row = await portable_riven.recommendation_result(
        host,
        event,
        port,
        scope,
        catalog,
        options,
        traits=traits,
        roll=roll,
        on_solve=on_solve,
    )
    row = {**row, "weapon": {**row["weapon"], **catalog, "category": weapon["category"]}}
    if "enemy" in target and target["enemy"] is None:
        row["evaluationTarget"] = {**row["evaluationTarget"], "enemyName": target["faction"]}
    return row


def _progress_notice(host, event):
    sent = False
    send = getattr(host, "_send_progress_notice", None)

    async def notify():
        nonlocal sent
        if not sent and send is not None and event is not None:
            sent = True
            text = ui("riven.recommend.calculating_in_the_background_this_usually_takes")
            platform_name = getattr(event, "get_platform_name", lambda: "")()
            if platform_name == "qq_official" and getattr(
                getattr(event, "message_obj", None), "group_id", None
            ):
                text += ui("riven.recommend.results_are_sent_automatically_within_qq_s")
            else:
                text += ui("riven.recommend.results_will_be_sent_automatically")
            await send(event, text)

    return notify


def _recommendation_error(exc):
    if isinstance(exc, (damage_engine.EngineUnreachable, damage_engine.EngineVersionMismatch)):
        return damage_engine.install_hint()
    if uses_tc_pack():
        if isinstance(exc, damage_engine.EngineTimeout):
            return ui("riven.build.the_request_timed_out_try_again_shortly")
        if isinstance(exc, QueueUnavailable):
            return ui("riven.recommend.queue_unavailable")
        if not isinstance(exc, portable_riven.CoverageUnavailable):
            return ui("riven.recommend.execution_failed")
    if isinstance(
        exc,
        (
            damage_engine.EngineTimeout,
            portable_riven.CoverageUnavailable,
        ),
    ):
        return str(exc)
    if isinstance(exc, (damage_engine.EngineError, QueueUnavailable)):
        detail = str(exc)
    else:
        detail = ui("riven.recommend.the_engine_response_was_incomplete_try_again")
    return ui("riven.recommend.standalone_engine_recommendations_unavailable", detail=detail)


def _xh_element(toks: list[str]) -> tuple[Optional[str], Optional[str]]:
    """从参数里认元素，返回 (中文名, WM 英文值)。

    认中英文全称与常见单字/简写（辐射 / radiation / 辐）；认不出返回 (None, None)。
    """
    reviewed = {}
    if toks and (view := i18n.legacy_chinese_view()):
        with i18n.use_lang(view.spec.id):
            reviewed = {fmt.lich_element_name(key): key for key in fmt.LICH_ELEM_CN}
    for t in toks:
        s = (t or "").strip().lower()
        if s in fmt.LICH_ELEM_EN:  # 中文全称
            return s, fmt.LICH_ELEM_EN[s]
        if s in fmt.LICH_ELEM_CN:  # 英文
            return fmt.LICH_ELEM_CN[s], s
        if s in fmt.LICH_ELEM_ALT:  # 单字 / 简写
            cn = fmt.LICH_ELEM_ALT[s]
            return cn, fmt.LICH_ELEM_EN[cn]
        if s in reviewed:
            return fmt.LICH_ELEM_CN[reviewed[s]], reviewed[s]
    return None, None


@dataclass
class _RivenInput:
    weapon: str
    positive: list
    negative: list
    hidden: int
    disposition: float
    unmatched: list


_LOCAL_STATUS_ABSENT = object()


def riven_read_selection(
    single_ocr, local_status=_LOCAL_STATUS_ABSENT, local_fallback=False
) -> str:
    """给定同一次配置与本地状态，复用真实入口的逐值选路规则；不读取任何服务。"""
    if local_status is _LOCAL_STATUS_ABSENT:
        return "single" if single_ocr is True else "dual"
    if local_status.get("ok") is not True:
        return "local"
    if local_status.get("enabled"):
        return "local_fallback" if local_fallback is True else "local"
    if single_ocr is True and local_status.get("enabled") is False:
        return "single"
    return "dual"


_EN_WR_DISPLAY_TO_ALIAS = {
    "Heat": "Heat Damage",
    "Additional Combo Count Chance": "Extra Combo Count Chance",
    "Heavy Attack Windup Speed": "Heavy Attack Wind Up Speed",
    "Critical Chance for Slide Attack": "Slide Critical Chance",
    "Magazine Reload While Holstered": "Reload While Holstered",
}


def _wr_stat_query_word(stat: str, cls: str) -> str:
    """将紫卡分析词条 ID 转为可被 parse_wr 无损解析的筛选词（修正 5 项英文展示名）。"""
    word = fmt._stat_name(stat, cls)
    return _EN_WR_DISPLAY_TO_ALIAS.get(word, word)


@dataclass(frozen=True)
class _ImageTitle:
    weapon: str
    recognized: str
    raw: str
    uncertain: bool


@dataclass(frozen=True)
class _ImageEvidence:
    title: _ImageTitle
    positive: list
    negative: list
    hidden: int
    semantic_count: int
    source: str
    title_note: str
    matches: list[dict]
    details: dict


async def _image_title(client, weapon_name, data, recognition, for_search, pending_image):
    """Confirm identity from the supplied title, transcript and exact catalog matches."""
    from ..riven_ocr_reader import observed_weapon_name, needs_title_confirmation

    unconfirmed_name = False
    _user_name = weapon_name.strip()
    observed_name = data.get("weapon")
    _ai_raw = observed_name.strip() if isinstance(observed_name, str) else ""
    _ai_name = observed_weapon_name(_ai_raw, matching.riven_tc_ids) or observed_weapon_name(_ai_raw)
    if canonical_id := data.get("weapon_id"):
        _ai_name = canonical_id
    weapon_name = _user_name or _ai_name
    # 独立窄读常保留了标题。用官方词表的精确/变体等价匹配恢复身份；
    # 拉丁自命名不能进入宽松子串搜索后误命中另一把武器。
    if for_search:
        canonical = observed_weapon_name(_ai_raw, riven_rating.match_weapon)
        if not canonical and needs_title_confirmation(_ai_raw):
            return pending_image(ui("riven.analysis.please_provide_the_weapon_name"))
        literal_names = {
            name
            for row in data.get("_line_decode", {}).get("rows", [])
            if not row.get("structural")
            and (name := observed_weapon_name(row.get("text", ""), riven_rating.match_weapon))
        }
        names = {*literal_names, canonical} - {""}
        recognized = [riven_rating.match_weapon(name) for name in sorted(names)]
        families = [
            {row["engine_id"] for row in riven_rating.related_weapons(matches)}
            for matches in recognized
        ]
        unconfirmed_name = not names and not _user_name
        if unconfirmed_name and not _ai_name:
            return pending_image(ui("riven.analysis.please_provide_the_weapon_name"))
        if families and not set.intersection(*families):
            return pending_image(ui("riven.analysis.check_the_card_title_both_readers_must"))
        weapon_name = canonical or next(iter(sorted(literal_names)), _user_name or _ai_name)
    elif not _user_name:
        from .. import matching as _identity_matching

        get_catalog = getattr(client, "wm_riven_weapons", None)
        if callable(get_catalog):
            catalog = await get_catalog()

            def exact_observed_name(query):
                if tc_ids := _identity_matching.riven_tc_ids(query):
                    if len(tc_ids) != 1:
                        return []
                    query = tc_ids[0]
                forms = set(_identity_matching.expand_variants(query))
                forms.add(_identity_matching.normalize(query))

                def catalog_forms(value):
                    # 模块部件卡面不印主要/次要后缀，词表可分两个模式；
                    # 保留模式候选交给后续代码，不替模型补武器后缀。
                    base = re.sub(
                        r"[_\s]*[（(](?:主要|次要|primary|secondary)[）)]\s*$",
                        "",
                        str(value or ""),
                        flags=re.I,
                    )
                    return {
                        _identity_matching.normalize(value or ""),
                        _identity_matching.normalize(base),
                    }

                return [
                    w
                    for w in catalog
                    if any(forms & catalog_forms(w.get(k)) for k in ("zh", "en", "url_name"))
                ]

            if not canonical_id:
                if name := observed_weapon_name(_ai_raw, exact_observed_name):
                    weapon_name = _ai_name = name
                elif needs_title_confirmation(_ai_raw):
                    return pending_image(ui("riven.analysis.please_provide_the_weapon_name"))
            main_hits = exact_observed_name(_ai_name) if _ai_name else []
            title_names = []
            for row in data.get("_line_decode", {}).get("rows", []):
                title = row.get("text", "")
                if not row.get("structural") and RA._is_riven_title(title):
                    name = observed_weapon_name(title, exact_observed_name)
                    if not name and needs_title_confirmation(title):
                        # 空格拆开的窄读词缀只能用主读的已确认身份排除歧义。
                        joined = re.sub(r"\s+(?=[a-z]{3,}$)", "-", title)
                        candidate = observed_weapon_name(joined, exact_observed_name)
                        if not any(w in main_hits for w in exact_observed_name(candidate)):
                            return pending_image(
                                ui("riven.analysis.please_provide_the_weapon_name")
                            )
                    if name and name not in title_names:
                        title_names.append(name)
            recognition["weapon_identity"] = {
                "json_name": _ai_name,
                "line_titles": title_names,
                "selected": weapon_name,
            }
            if len(title_names) == 1:
                title_name = title_names[0]
                title_hits = exact_observed_name(title_name)
                if main_hits and not any(w in title_hits for w in main_hits):
                    return pending_image(
                        ui("riven.analysis.the_two_readers_found_different_official_weapon")
                    )
                if not canonical_id or not main_hits:
                    tc_ids = matching.riven_tc_ids(title_name)
                    weapon_name = tc_ids[0] if len(tc_ids) == 1 else title_name
                recognition["weapon_identity"].update(
                    selected=weapon_name, source="line_title_exact"
                )
            elif not main_hits and re.fullmatch(r"[A-Za-z\s-]+", _ai_name):
                return pending_image(ui("riven.analysis.only_the_latin_suffix_was_read_the"))
            elif not main_hits:
                unconfirmed_name = True
        else:
            unconfirmed_name = not riven_rating.card_weapon_name(_ai_raw)

    return _ImageTitle(weapon_name, _ai_name, _ai_raw, unconfirmed_name)


async def _read_riven_image_evidence(self, typed, data, for_search, pending_image):
    """Resolve the title once, then reconcile the line reader and semantic reader."""
    from ..riven_ocr_reader import has_upgrade_preview

    weapon_name, hidden = typed.weapon, typed.hidden
    nearmiss_note = ""
    rev = {v: k for k, v in RIVEN_STAT_ZH.items()}
    if i18n.tc_commands():
        rev.update(fmt.tc_riven_stat_aliases())
    if has_upgrade_preview(data):
        return Reply(raw_text=ui("riven.ocr.upgrade_preview"))
    if (data.get("_local_ocr") or {}).get("name_normalized"):
        raw_name = data.get("weapon_raw") or ""
        canonical_name = data.get("weapon") or ""
        nearmiss_note = ui(
            "riven.analysis.locally_recognized_name_calculated_as_the_only",
            raw_name=raw_name,
            canonical_name=canonical_name,
        )
        logger.info("紫卡原名归一：状态=已采信，类别=唯一数值可行候选")
    stats_pos, stats_neg = self._normalize_llm_stats(data, rev)
    # 语义表未识别项不能静默当作不存在。
    _splice_sem_count = sum(
        len(self._iter_stat_pairs(data.get(k))) for k in ("positive", "negative")
    )
    splice_input_incomplete = (
        bool(data.get("_numeric_precision_unsafe"))
        or _splice_sem_count > len(stats_pos) + len(stats_neg)
        or any(
            key in data and not isinstance(data[key], (list, tuple, dict))
            for key in ("positive", "negative")
        )
    )
    recognition = data.get("_recognition") or {}
    stat_name_matches = [
        row["name_match"]
        for row in recognition.get("stat_normalization", [])
        if row.get("decision") == "accepted" and row.get("name_match")
    ]
    recognition["selected_stat_source"] = "semantic_json"

    title = await _image_title(
        getattr(self, "client", None), weapon_name, data, recognition, for_search, pending_image
    )
    if isinstance(title, Reply):
        return title
    return _review_riven_lines(
        self,
        title,
        data,
        rev,
        recognition,
        for_search,
        pending_image,
        stats_pos,
        stats_neg,
        hidden,
        _splice_sem_count,
        splice_input_incomplete,
        stat_name_matches,
        nearmiss_note,
    )


def _review_riven_lines(
    self,
    title,
    data,
    rev,
    recognition,
    for_search,
    pending_image,
    stats_pos,
    stats_neg,
    hidden,
    _splice_sem_count,
    splice_input_incomplete,
    stat_name_matches,
    nearmiss_note,
):
    """Conflicting or incomplete observations must be confirmed before pricing."""
    weapon_name = title.weapon
    source_note = ui("riven.analysis.image_recognition")
    # ★ 2026-09-27：优先采信「卡面文字行」，而不是模型给的语义词条表。
    #   故障实证（服务器日志 01:11:52）：4 行卡面被吐成 7 条 —— 负词条
    #   那行拆成「触发」「持续」「触发时间」三份 + 凭空一条「滑暴」，
    #   词条数校验直接报「4 正 2 负」把整张卡挡掉。行由**窄读那一路**
    #   （`_RIVEN_LINE_PROMPT`）照抄，读全（2~3 正、≤1 负）才采信，
    #   否则退回语义 JSON 的词条表。
    _lines = data.get("lines")
    if isinstance(_lines, str):
        _lines = _lines.splitlines()
    if isinstance(_lines, (list, tuple)) and _lines:
        if for_search:
            # 仅跳过本地词表精确确认的武器标题，数值行仍交原解析器。
            _lines = [line for line in _lines if not riven_rating.card_weapon_name(str(line))]
        line_name_matches = []
        _lp, _ln, _legal, _notes = self._riven_lines_legal(_lines, normalization=line_name_matches)
        hidden = RA.hidden_line_count(_lines)
        # ★ 2026-10-02 两路交叉校验（问题1）：行读**条数少于语义表**时也
        #   不许覆盖 —— 行读没报错也可能整行没抄（模型直接漏一行，不会产生
        #   notes）。但语义表自身必须**合法**才让位，否则会把 2026-09-27
        #   修掉的「语义表拆条/多条」老 bug 放回来（那次语义表 4 正 2 负）。
        _n_line = len(_lp) + len(_ln)
        # null 名称或值仍是原卡的一行，完整行读须覆盖原始分母。
        _n_sem = _splice_sem_count
        _raw_count_legal = bool(
            RA.count_candidates(
                len(self._iter_stat_pairs(data.get("positive"))),
                len(self._iter_stat_pairs(data.get("negative"))),
                hidden,
            )
        )
        _normalized_count_legal = bool(RA.count_candidates(len(stats_pos), len(stats_neg), hidden))
        _sem_legal = _raw_count_legal and _normalized_count_legal and not splice_input_incomplete
        logger.info(
            "紫卡行解析：%d 正 %d 负 %d 未揭示（模型语义表 %d 正 %d 负），跳过 %d 条",
            len(_lp),
            len(_ln),
            hidden,
            len(stats_pos),
            len(stats_neg),
            len(_notes),
        )

        # 对齐两路已有词条，只选某一路完整集合；不把两路拼成新卡。
        def evidence_rows(pos, neg):
            return {
                (sid, bucket, format(Decimal(str(value)).normalize(), "f"))
                for pairs, bucket in ((pos, "positive"), (neg, "negative"))
                for sid, value in pairs
            }

        semantic = evidence_rows(stats_pos, stats_neg)
        literal = evidence_rows(_lp, _ln)
        shared_ids = {r[0] for r in semantic} & {r[0] for r in literal}
        conflicts = sorted(
            sid
            for sid in shared_ids
            if {r[1:] for r in semantic if r[0] == sid} != {r[1:] for r in literal if r[0] == sid}
        )
        selection = {
            "semantic": sorted(semantic),
            "line": sorted(literal),
            "conflicts": conflicts,
            "line_notes": list(_notes),
            "semantic_raw_count": _n_sem,
            "line_count": _n_line,
            "selected": None,
            "reason": "unresolved_evidence",
        }
        recognition["stat_selection"] = selection
        selection["unknown_semantic_rows_retained"] = [
            row
            for row in recognition.get("stat_normalization", [])
            if row.get("decision") != "accepted"
        ]
        unknown_rows = selection["unknown_semantic_rows_retained"]
        remaining = literal - semantic
        # null 只能由另一条实际观察唯一补足；未知名称、非法值不得借完整行洗白。
        reconciled, unknown_unresolved = [], False
        for row in unknown_rows:
            matches = []
            title_attached_value = (
                row.get("decision") == "unknown_or_ambiguous_name"
                and row.get("raw_name") == weapon_name
                and row.get("raw_value") is not None
            )
            if row.get("decision") == "unknown_name_or_value" or title_attached_value:
                for candidate in remaining:
                    sid, bucket, value = candidate
                    raw_name, raw_value = row.get("raw_name"), row.get("raw_value")
                    if (
                        raw_name is not None
                        and not title_attached_value
                        and self._stat_id_from_name(str(raw_name), rev) != sid
                    ):
                        continue
                    if raw_value is None:
                        if raw_name is None and bucket != row.get("input_bucket"):
                            continue
                    else:
                        probe = {row["input_bucket"]: [[RIVEN_STAT_ZH.get(sid, sid), raw_value]]}
                        pp, pn = self._normalize_llm_stats(probe, rev)
                        if candidate not in evidence_rows(pp, pn):
                            continue
                    matches.append(candidate)
            if len(matches) != 1:
                unknown_unresolved = True
                break
            remaining.remove(matches[0])
            reconciled.append({"observation": row, "line_candidate": matches[0]})
        selection["null_reconciliation"] = reconciled
        # 主JSON把标题/尾注错装进词条，或把四行都放到正面桶时，
        # 已失去合法卡面结构。它不能否决独立、完整且无重复的逐行观察。
        # 两路各自合法时仍保留数值冲突与短读检查。
        line_ids = [sid for sid, _value in _lp + _ln]
        # 未知词条仍保留；只有可证明的包装破损/桶极性非法，才走布局恢复。
        # null 或陌生名称本身不是丢弃整路证据的理由。
        malformed_pairs = any(
            isinstance(row, (list, tuple)) and len(row) != 2
            for key in ("positive", "negative")
            for row in (data.get(key) if isinstance(data.get(key), list) else [])
        )
        embedded_conflicts = any(
            isinstance(row.get("raw_value"), dict) and "invalid_observation" in row["raw_value"]
            for row in unknown_rows
        )
        metadata_rows = [
            row
            for row in unknown_rows
            if any(
                re.fullmatch(
                    r"(?:段位|精通段位|等级需求|循环次数|内融值)\s*[:：]?\s*\d+",
                    str(row.get(key) or ""),
                )
                for key in ("raw_name", "raw_value")
            )
        ]
        layout_broken = (
            not _raw_count_legal
            or (not _normalized_count_legal and not unknown_rows)
            or malformed_pairs
            or bool(metadata_rows)
        )
        required_count = min(_n_sem - len(metadata_rows), 4)
        selection.update(
            conflicting_embedded_values=embedded_conflicts,
            semantic_count_legal=_normalized_count_legal,
            semantic_layout_broken=layout_broken,
            semantic_metadata_rows=metadata_rows,
            required_line_count=required_count,
        )
        if (
            _legal
            and not _sem_legal
            and layout_broken
            and not data.get("_numeric_precision_unsafe")
            and len(set(line_ids)) == len(line_ids)
            and _n_line + hidden >= required_count
        ):
            stats_pos, stats_neg = _lp, _ln
            source_note = ui("riven.analysis.image_recognition_line_by_line")
            stat_name_matches = line_name_matches
            recognition["selected_stat_source"] = "line_read"
            recognition["line_stat_normalization"] = line_name_matches
            splice_input_incomplete = False
            selection.update(selected="line_read", reason="recover_invalid_semantic_layout")
        elif conflicts or data.get("_numeric_precision_unsafe") or unknown_unresolved:
            splice_input_incomplete = True
            selection["reason"] = (
                "numeric_precision_unknown"
                if data.get("_numeric_precision_unsafe")
                else "unknown_semantic_unresolved"
                if unknown_unresolved
                else "cross_route_conflict"
            )
        elif _legal and semantic <= literal and _n_line >= _n_sem:
            stats_pos, stats_neg = _lp, _ln
            source_note = ui("riven.analysis.image_recognition_line_by_line")
            stat_name_matches = line_name_matches
            recognition["selected_stat_source"] = "line_read"
            recognition["line_stat_normalization"] = line_name_matches
            splice_input_incomplete = False
            selection.update(selected="line_read", reason="complete_existing_superset")
        elif _legal and not _sem_legal and not splice_input_incomplete:
            stats_pos, stats_neg = _lp, _ln
            source_note = ui("riven.analysis.image_recognition_line_by_line")
            stat_name_matches = line_name_matches
            recognition["selected_stat_source"] = "line_read"
            splice_input_incomplete = False
            selection.update(selected="line_read", reason="recover_invalid_semantic_layout")
        elif _legal and literal <= semantic and _sem_legal and not splice_input_incomplete:
            selection.update(selected="semantic_json", reason="complete_existing_superset")
        else:
            splice_input_incomplete = True
        if any(not RA.is_missing_polarity_note(note) for note in _notes):
            splice_input_incomplete = True
            selection.update(selected=None, reason="unparsed_suspected_line")
    if splice_input_incomplete:
        return pending_image(ui("riven.analysis.some_stat_names_values_or_text_lines"))
    if not (stats_pos or stats_neg):
        return pending_image(ui("riven.analysis.no_confirmable_stats_were_read_please_check"))
    if not weapon_name:
        # ★ 2026-09-25 ruff F821 修复：原写成未定义的 `abbr`，这条路一走
        #   就 NameError（用户拿到内部错误而不是下面这条提示）。
        hint = " ".join(f"{_analysis_stat_hint(sid)}{num:g}" for sid, num in stats_pos)
        return err_card(
            ui("riven.analysis.stats_were_read_from_the_image_but"),
            ui("riven.analysis.resend_in_text_form_rivenanalysis_weapon", hint=hint),
            title=ui("riven.analysis.riven_analysis"),
        )

    return _ImageEvidence(
        title,
        stats_pos,
        stats_neg,
        hidden,
        _splice_sem_count,
        source_note,
        nearmiss_note,
        stat_name_matches,
        recognition,
    )


async def _resolve_riven_weapon(
    client,
    typed,
    image_data,
    weapon_name,
    _ai_name,
    _ai_raw,
    unconfirmed_name,
    stats_pos,
    stats_neg,
    count_cands,
    pending_image,
):
    """Resolve name and weapon class. Only one feasible near match may be selected."""
    nearmiss_note = ""
    weapon = None
    if not unconfirmed_name:
        try:
            weapon = await client.resolve_riven_weapon(weapon_name.strip())
        except Exception as exc:  # noqa: BLE001 - try the family fallback
            logger.debug("紫卡武器名回退 (%s)", type(exc).__name__)
            weapon = None
    if (
        not weapon
        and image_data is not None
        and not typed.weapon
        and matching.is_riven_title_variant_suffix(weapon_name)
    ):
        return pending_image(ui("riven.analysis.please_provide_the_weapon_name"))
    if not weapon and not unconfirmed_name:
        # 变体兜底：棱晶·X / Prime X → 母武器（WM 紫卡表只挂母武器，
        # 变体倾向取母武器值）
        import re as _re2

        base = _re2.sub(r"^(棱晶|Prime|P)", "", weapon_name.strip())
        base = _re2.sub(r"\s*Prime\s*$", "", base, flags=_re2.I)
        if base != weapon_name.strip():
            weapon = await client.resolve_riven_weapon(base)
    # ★ 2026-10-07：反向兜底一跳 —— 手输名认不出时，用**卡面 OCR 名**再试一次
    #   （用户手输写错、卡面反倒读对的情形）。纯图路径下 weapon_name 已等于
    #   _ai_name，此跳自然不触发（行为与改动前逐字一致）。
    if (
        not weapon
        and _ai_name
        and _ai_name != weapon_name.strip()
        and riven_rating.card_weapon_name(_ai_raw)
    ):
        weapon = await client.resolve_riven_weapon(_ai_name)
    # ★ 2026-10-07 近形字兜底（解析链最后一跳）：卡面名被 OCR 读成**近形字**时
    #   （线上实证：冰凇 → 冰松，10:59/17:11/17:13 三次），2 字名的 difflib
    #   ratio 恰 0.5 < 模糊档阈值 0.75 ⇒ 正常链路、模糊层、候选提示全都捞不回。
    #   取「等长 + 仅 1 字不同」的表内名，**用卡面数值可行性当闸门**：
    #     · 唯一可行 ⇒ 采纳，并在卡面注明「识别名 → 实际按哪个名算」；
    #     · 多个可行 ⇒ 不猜，把它们列进候选提示；
    #     · 一个都不行 ⇒ 维持原回落（与改动前一致）。
    #   闸门保证这不是纯字面替换 —— 数值不吻合的错配会被自己挡掉。
    _near_names: list[str] = []
    if not weapon:
        _feas: list[tuple[dict, float]] = []
        for _c in await client.nearmiss_riven_weapons(weapon_name.strip(), n=sys.maxsize):
            if RA.class_estimated(_c.get("riven_type"), _c.get("group")):
                continue
            _ccls = RA.weapon_class(_c.get("riven_type", ""), _c.get("group", ""))
            _ccls = RA.kitgun_mode_class(
                _c.get("en") or _c.get("zh") or "", _ccls, _c.get("riven_type") or ""
            )
            _cd = RA.UNIFIED_DISPOSITION
            if _cd > 0 and any(
                RA.observed_stats_fit(
                    stats_pos,
                    stats_neg,
                    _ccls,
                    _c,
                    counts=_counts,
                )
                for _counts in count_cands
            ):
                _feas.append((_c, _cd))
        if len(_feas) == 1:
            weapon, _near_disp = _feas[0]
            # 纪律（2026-09-02 形近容错立的规矩）：**禁静默改判** —— 采纳时
            # 既写卡面注记，也留状态日志；原始识别名不进入日志。
            logger.info(
                "近形字兜底：状态=已采信，类别=唯一数值可行候选，倾向 %g",
                _near_disp,
            )
            nearmiss_note = ui(
                "riven.analysis.card_name_calculated_as_values_match_disposition",
                raw_name=weapon_name.strip(),
                disposition=f"{_near_disp:g}",
                weapon=_riven_name(weapon),
            )
        elif _feas:
            _near_names = [_riven_name(candidate) or "" for candidate, _ in _feas]
    if not weapon:
        tips = await client.suggest_riven_weapons(weapon_name.strip())
        if not tips and _near_names:
            tips = _near_names[:3]
        # ★ 2026-10-07 删除一条旧提示：原文是一条「模块化
        #   武器请连腔体与模式一起重发」的补发指引（附示例）。删除理由：
        #   ① 增幅器（Amp）**没有紫卡**（`_VEILED_SLUGS` 八大类无 Amp、紫卡表
        #      670 条也没有 Amp 条目），列出来就是错的；
        #   ② 魔典/Zaw 没有主要/次要之分（Zaw=近战、魔典=副手），与该指引的
        #      「带模式」前提不符；
        #   ③ 组合枪已能按卡面数值反推主要/次要（家族候选按模式换基值列 +
        #      最近邻判据），再让人「带模式重发」是过时指引；
        #   ④ 线上日志实证（2026-10-07 10:59 / 17:11 / 17:13 三次）：卡面
        #      **有**武器名、只是被 OCR 读成近形字（冰凇→冰松）时它照样弹出来，
        #      答非所问（群里当场质疑「你不识字啊」）。
        return err_card(
            ui("riven.analysis.riven_weapon_not_found", weapon=weapon_name.strip()),
            (ui("riven.weapon.suggestion_hint") if tips else ui("riven.weapon.official_hint")),
            (ui("riven.disposition.did_you_mean"), ui("common.list_separator").join(tips))
            if tips
            else "",
            title=ui("riven.analysis.riven_analysis"),
        )
    cls = RA.weapon_class(weapon.get("riven_type", ""), weapon.get("group", ""))
    _kitgun_type = weapon.get("riven_type") or ""
    # ★ 2026-10-03：WM 拆分行（捕月（主要）等 (Primary)/(Secondary) 行）
    # riven_type/group 为空 ⇒ weapon_class 回落「rifle」会拿错基值。
    # 基名行在表里 ⇒ 继承基名行的类别。
    if not (weapon.get("riven_type") or weapon.get("group")):
        _mb = re.match(r"^(.+?)\s*\([^)]+\)\s*$", (weapon.get("en") or "").strip())
        if _mb:
            _base_w = await client.resolve_riven_weapon(_mb.group(1))
            if (
                _base_w
                and matching.normalize(_base_w.get("en")) == matching.normalize(_mb[1])
                and (_base_w.get("riven_type") or _base_w.get("group"))
            ):
                _kitgun_type = _base_w.get("riven_type") or ""
                cls = RA.weapon_class(_base_w.get("riven_type", ""), _base_w.get("group", ""))
    # 组合枪的主要和次要模式共用手枪紫卡基值。
    cls = RA.kitgun_mode_class(weapon.get("en") or weapon.get("zh") or "", cls, _kitgun_type)

    return weapon, cls, nearmiss_note


def _riven_decimal_candidates(
    stats_pos, stats_neg, count_cands, hidden, cls, disp, stat_multipliers, *, from_image
):
    """Retain original image magnitudes. Text-only input supports inferred decimal fixes."""
    decimal_fix: list[str] = []
    # 词条数（决定系数）：有「？？？」未揭示词条时按总行数定；3 行无负词条两可
    # （3+0 / 2+1）⇒ 用卡面数值挑能吻合的那个，都不吻合按先列的（未揭示当正）算
    counts = count_cands[0]
    if len(count_cands) > 1:
        counts = next(
            (
                c
                for c in count_cands
                if RA.disp_feasible(
                    stats_pos, stats_neg, cls, disp, counts=c, stat_multipliers=stat_multipliers
                )
            ),
            counts,
        )
    # 问号行折行时候选按少算（见 count_candidates）⇒ 未揭示条数以选定的词条数为准
    if hidden:
        hidden = max(0, counts[0] + counts[1] - len(stats_pos) - len(stats_neg))

    def _fix_decimal(pairs, negative: bool):
        out = []
        for sid, v in pairs:
            lo, hi = RA.stat_range(
                sid, cls, disp, *counts, negative=negative, stat_multipliers=stat_multipliers
            )
            if not lo or not hi:
                out.append((sid, v))
                continue
            if not (lo * 0.7 <= v <= hi * 1.4):
                v10 = v / 10.0
                if lo * 0.85 <= v10 <= hi * 1.15:
                    if not from_image:
                        decimal_fix.append(f"{RA.fmt_value(sid, v)} → {RA.fmt_value(sid, v10)}")
                        v = v10
                    else:
                        decimal_fix.append(
                            ui(
                                "riven.analysis.original_inferred_candidate",
                                original=RA.fmt_value(sid, v),
                                candidate=RA.fmt_value(sid, v10),
                                stat=fmt._stat_name(sid, cls),
                            )
                        )
            out.append((sid, v))
        return out

    stats_pos = _fix_decimal(stats_pos, False)
    stats_neg = _fix_decimal(stats_neg, True)

    return stats_pos, stats_neg, counts, hidden, decimal_fix


@dataclass(frozen=True)
class _DispositionDecision:
    counts: tuple[int, int]
    verdict: str
    note: str
    legacy: bool
    missing_negative: str
    missing_positive: str
    manual_note: str


def _legacy_disposition_interval(pos, neg, cls, counts, multipliers):
    """Use pre-U45 physical bases only to check a pre-retirement screenshot."""
    from ..riven_pools import PHYSICAL_STATS

    # Keep an archived base for the screenshot check when current physical values change.
    # Preserve weapon-specific multipliers (notably Coda Motovore) and the raw values.
    factors = dict(multipliers)
    physical = {sid for sid, _ in (*pos, *neg) if sid in PHYSICAL_STATS}
    old = {"archgun": 90.0, "melee": 119.7}.get(cls, 119.97)
    for sid in physical:
        current = RA._base_value(sid, cls)
        if not current:
            return None, None
        factors[sid] = factors.get(sid, 1.0) * (old / current)
    lo, hi = RA.disposition_interval(pos, neg, cls, counts=counts, stat_multipliers=factors)
    # A card made at 1.2 between retirement and U45 also uses the previous bases.
    # Do not attribute such a card to a particular historical variant.
    if physical and lo is not None and lo <= RA.UNIFIED_DISPOSITION <= hi:
        return None, None
    return lo, hi


async def _riven_disposition(
    client,
    weapon,
    stats_pos,
    stats_neg,
    counts,
    hidden,
    cls,
    disp,
    disp_override,
    mother_name,
    legacy_disp,
    stat_multipliers,
):
    """Old dispositions explain warnings only. They never update the user's input."""
    hidden_fix_note = ""
    # 负词条可能被漏识别：卡面负词条常写成「x0.55 对 Corpus 的伤害」这类
    # 乘数形式，vision 容易整行丢掉 —— 词条数系数会从 (n正,1)=0.9375
    # 错成 (n正,0)=0.75，区间整体偏小 20%，表现为「卡面数值与倾向都不吻合」。
    # 判据：0 负解释不了、1 负能解释 → 按 1 负算（区间只依赖正词条系数）。
    neg_fix_note = ""
    if (
        not stats_neg
        and len(stats_pos) == 3
        and not hidden
        and not RA.disp_feasible(stats_pos, [], cls, disp, stat_multipliers=stat_multipliers)
        and RA.disp_feasible(
            stats_pos, [], cls, disp, counts=(3, 1), stat_multipliers=stat_multipliers
        )
    ):
        counts = (3, 1)
        neg_fix_note = ui(
            "riven.analysis.the_card_may_have_one_more_unread", positive=3, negative=1
        )
    # ── 倾向吻合检查 ────────────────────────────────────────────────
    # ★ 2026-10 DE 取消倾向后，家族变体（棱晶/Prime/赤毒…）与组合枪主/次模式都按同一个
    #   1.2 算，原先「按数值反推该按谁的倾向算」整段退役。数值对不上只剩三种原因：
    #   武器认错、词条读错，或是**取消前的旧截图**（数值还没按 1.2 缩放）——
    #   最后一种用取消前的旧倾向（本地静态表，不再更新）对一下，命中就明说。
    infer_note = ""
    verdict = ""  # 卡首「判定」一行（短结论；完整说明仍在下面的提示行里）
    legacy_verdict = False  # 命中「取消前旧倾向」的旧截图判定
    if not RA.disp_feasible(
        stats_pos, stats_neg, cls, disp, counts=counts, stat_multipliers=stat_multipliers
    ):
        iv = _legacy_disposition_interval(stats_pos, stats_neg, cls, counts, stat_multipliers)
        verdict = ui("riven.analysis.card_values_do_not_match_disposition", disp=f"{disp:g}")
        infer_note = ui(
            "riven.analysis.card_values_do_not_match_disposition_please", disp=f"{disp:g}"
        )
        if iv[0] and not disp_override:
            _old = [(mother_name, legacy_disp)] if legacy_disp > 0 else []
            _old += list(await client.riven_family(weapon))
            _hit = [n for n, v in _old if iv[0] <= float(v) <= iv[1]]
            if _hit:
                legacy_verdict = True
                verdict = ui("riven.analysis.likely_an_old_screenshot_from_before_dispositions")
                infer_note = ui(
                    "riven.analysis.card_values_match_the_old_pre_removal",
                    disp=f"{disp:g}",
                    old_disposition=ui("common.list_separator").join(_hit[:3]),
                )
        # 识别模型可能干脆不念「？？？」那行（2026-10-24）⇒ 条数少一条、区间整体偏移。
        # 不是旧截图、**多一条正词条**就吻合 ⇒ 按多一条算并明说（同上方负词条兜底的闸门思路）
        _more = (counts[0] + 1, counts[1])
        if (
            not legacy_verdict
            and not hidden
            and _more in RA.FACTOR
            and RA.disp_feasible(
                stats_pos, stats_neg, cls, disp, counts=_more, stat_multipliers=stat_multipliers
            )
        ):
            counts = _more
            verdict = infer_note = ""
            hidden_fix_note = ui(
                "riven.analysis.the_card_may_have_one_more_unread",
                positive=counts[0],
                negative=counts[1],
            )
    disp_note = (
        ui(
            "riven.analysis.calculated_with_your_manual_disposition_de_has",
            disp=f"{disp:g}",
            unified=f"{RA.UNIFIED_DISPOSITION:g}",
        )
        if disp_override
        else ""
    )

    return _DispositionDecision(
        counts, verdict, infer_note, legacy_verdict, neg_fix_note, hidden_fix_note, disp_note
    )


def _riven_splice_details(
    weapon,
    stats_pos,
    stats_neg,
    cls,
    disp,
    hidden,
    class_est_note,
    decision,
    splice_unmatched_numeric,
    splice_input_incomplete,
    stat_multipliers,
):
    """Use only observed traits for fusion and quotes. Unknown inputs block a live quote."""
    counts, verdict, legacy_verdict = decision.counts, decision.verdict, decision.legacy
    neg_fix_note, hidden_fix_note = decision.missing_negative, decision.missing_positive
    splice_stats_pos = list(stats_pos)
    splice_stats_neg = list(stats_neg)
    # 融合预测只消费实际读到的最终词条；接口与展示样式独立。
    from .. import matching as _splice_matching
    from .. import riven_pools as RP

    _weapon_forms = {
        _splice_matching.normalize(weapon.get(k) or "") for k in ("zh", "en", "url_name")
    }
    if any(_splice_matching.normalize(t) not in _weapon_forms for t in splice_unmatched_numeric):
        splice_input_incomplete = True
    _splice_pool = RP.class_pool(cls)
    _splice_root, _splice_members = RP.family_members(weapon.get("en") or "")
    _splice_allowed: dict[str, set[str]] = {}
    for positive, polarity in ((True, "positive"), (False, "negative")):
        available, _ = RP.available(cls, _splice_root, _splice_members, positive=positive)
        for sid in available:
            _splice_allowed.setdefault(sid, set()).add(polarity)
    # 当前词条池之外也可能有古董卡或例外；不能直接宣称可融合。
    # 物理占比属于有例外的推导，本功能不把它升级为已有词条的硬闸门。
    _splice_unverified = bool(_splice_pool) and any(
        sid not in RP.PHYSICAL_STATS and polarity not in _splice_allowed.get(sid, ())
        for rows, polarity in ((splice_stats_pos, "positive"), (splice_stats_neg, "negative"))
        for sid, _ in rows
    )
    _splice_block = ""
    if class_est_note:
        _splice_block = "unknown_weapon_class"
    elif _splice_unverified:
        _splice_block = "unverified_weapon_traits"
    elif disp != RA.UNIFIED_DISPOSITION:
        _splice_block = "non_current_disposition"
    elif verdict:
        _splice_block = "legacy_values" if legacy_verdict else "unverified_values"
    splice_preview = RA.splice_preview(
        splice_stats_pos,
        splice_stats_neg,
        cls,
        disp,
        counts=counts,
        hidden=hidden,
        incomplete=bool(splice_input_incomplete or neg_fix_note or hidden_fix_note),
        pool=_splice_pool,
        allowed_missing=_splice_allowed,
        blocked_reason=_splice_block,
        stat_multipliers=stat_multipliers,
    )
    # 只用实际读到且完整可信的输入，不把条数推断的占位值当作用户词条。
    _price_complete = (
        not hidden
        and not splice_input_incomplete
        and not (neg_fix_note or hidden_fix_note or _splice_block)
        and counts == (len(splice_stats_pos), len(splice_stats_neg))
        and splice_preview.get("status") in {"ready", "already_spliced", "no_match"}
        and all(math.isfinite(v) and v > 0 for _, v in splice_stats_pos + splice_stats_neg)
    )

    return splice_preview, _price_complete


def _riven_analysis_actions(
    self,
    reply,
    weapon,
    can_actions,
    target_args,
    name,
    disp,
    cls,
    stats_pos,
    stats_neg,
    analysis_kw,
    price_ref,
    splice_preview,
    title,
    lines,
):
    """Build pagination and follow-up actions without issuing another request."""
    from ..command_catalog import _global_disabled_commands

    recommend_enabled = "loadoutrecommend" not in _global_disabled_commands(
        getattr(self, "cfg", None)
    )
    replay_line = ""
    if recommend_enabled and target_args:
        query = (
            _riven_name(weapon)
            if uses_tc_pack()
            else (_disp_name(weapon) if is_en() else weapon.get("zh") or _disp_name(weapon))
        )
        command = ui("riven.analysis.loadoutrecommend")
        line = ui("riven.analysis.replay_with_selected_target")
        replay_line = f"{line}{command} {query} {' '.join(target_args)}"
        lines.append(replay_line)
    reply.riven_splice = splice_preview
    # 融合建议超过首屏条数：图片 / 纯文字出第 2 页「续页」（当前卡的剩余预测）；
    # QQ Markdown 一条消息列全部（文字可滚动，不必拆页）。区间「~」在 Markdown 里会被当删除线，
    # Markdown 正文换成全角「～」，图片与纯文字不变。
    more = fmt.fmt_riven_splice_more(name, cls, splice_preview)
    if more:
        reply.pages = [(title, lines), more]
    try:  # 服务器以包成员加载，相对导入才可靠（同上）
        from ..card_text import card_markdown
    except ImportError:  # pragma: no cover - 本地直跑
        from core.card_text import card_markdown
    _, full = (
        fmt.fmt_riven_analysis(name, disp, cls, stats_pos, stats_neg, **analysis_kw)
        if more
        else (title, lines)
    )
    if (getattr(self, "cfg", None) or {}).get("qq_markdown_cards", True):
        if more and replay_line:
            full.append(replay_line)
        reply.markdown = card_markdown(
            title, [x.replace("~", "～") for x in full], reply.footer.replace("~", "～")
        )
    query_name = (
        _riven_name(weapon)
        if uses_tc_pack()
        else _disp_name(weapon)
        if is_en()
        else weapon.get("zh") or weapon.get("en") or weapon.get("url_name")
    )
    if can_actions and query_name:
        reply.actions.extend(
            [
                Action(
                    ui("button.riven_ranges"),
                    ui("riven.analysis.rivenranges", query_name=query_name),
                ),
                Action(
                    ui("riven.analysis.disposition"),
                    ui("riven.analysis.dispo", query_name=query_name),
                ),
            ]
        )
        if recommend_enabled and len(riven_rating.match_weapon(query_name)) == 1:
            reply.actions.append(
                Action(
                    ui("riven.analysis.reference_build"),
                    ui("riven.analysis.loadoutrecommend_detail", query_name=query_name)
                    + (" " + " ".join(target_args) if target_args else ""),
                )
            )
        if price_ref is not None:
            # 与卡上「匹配条件」同一组词条；wr 认短名与「负」前缀
            words = [_wr_stat_query_word(s, cls) for s in price_ref["pos"]] + [
                ui("riven.analysis.neg") + _wr_stat_query_word(s, cls) for s in price_ref["neg"]
            ]
            reply.actions.append(
                Action(
                    riven_quotes.same_stat_listings(),
                    f"wr {query_name} {' '.join(words)}",
                )
            )
    return reply


class RivenCommands:
    """Mixin：紫卡分析 / 倾向 / 玄骸拍卖 handler（挂载于 main.WarframeSDJK）。"""

    async def _h_xh(self, parsed, event, platform) -> Reply:
        """玄骸拍卖查询（WM lich auctions）。

        覆盖**三类**：赤毒 Kuva（type=lich）/ 信条 Tenet（type=sister）/
        科达 Coda（type=coda，WM 未开放则提示无挂单）。
        1986 年这个指令只查了 lich，信条武器必然「未找到」—— 2026-09-18 修。

        分支筛选：``xh 武器名 [元素] [数值]``
          · 元素：中文（辐射/毒素/火焰…）或英文（radiation/toxin…）
          · 数值：伤害加成下限（如 ``50`` 表示只要 ≥50%）
        """
        toks = parsed.content or []
        if not toks:
            _n_alias = len(self.client._aliases.get("lich_items", {}))
            return err_card(
                ui("lich.no_weapon"),
                ui("lich.no_weapon_fix"),
                (ui("common.usage"), ui("lich.usage_text")),
                ui("lich.examples"),
                (ui("lich.elements_label"), ui("lich.elements_list")),
                (ui("lich.known_label"), ui("lich.known_count", count=_n_alias)),
                title=riven_quotes.listing_title(lich=True),
            )
        max_words = max(
            (len(name.split()) for name in self.client._aliases.get("lich_items", {})), default=1
        )
        first, used, slug = toks[0], 1, None
        for size in range(min(max_words, len(toks)), 0, -1):
            candidate = " ".join(toks[:size])
            official = matching.riven_tc_ids(candidate)
            if len(official) == 1:
                slug = self.client.resolve_lich_weapon(official[0], fuzzy=False)
            if not slug and size > 1:
                slug = self.client.resolve_lich_weapon(candidate, fuzzy=False)
            if slug:
                first, used = candidate, size
                break
        if not slug:
            if len(toks) > 1 and first.casefold() in {
                "kuva",
                "tenet",
                "coda",
                "赤毒",
                "信条",
                "终幕",
            }:
                first = parsed.content_str
            else:
                slug = self.client.resolve_lich_weapon(first) or await self._lich_slug_by_riven(
                    first
                )
        if not slug:
            near = fuzzy_hits(first, list(self.client._aliases.get("lich_items", {})), n=3) or []
            return err_card(
                ui("lich.not_found", query=first),
                ui("lich.not_found_fix"),
                (ui("common.did_you_mean"), ui("common.list_separator").join(near)) if near else "",
                title=riven_quotes.listing_title(lich=True),
            )

        info = self.client.lich_weapon_info(slug)
        if uses_tc_pack():
            name = term(
                f"asset:market/lich/{slug}", "name", official_en=info.get("en", "")
            ).display()
        else:
            name = (info.get("en") or slug) if is_en() else (info.get("zh") or slug)
        kind = info.get("type") or "lich"
        toks_tail = toks[used:]
        eph_terms = {ui("lich.ephemera", "zh")}
        if view := i18n.legacy_chinese_view():
            eph_terms.add(ui("lich.ephemera", view.spec.id))
        want_eph = any(
            t.casefold() == "ephemera" or any(word in t for word in eph_terms) for t in toks_tail
        )
        elem_cn, elem_en = _xh_element(toks_tail)
        min_dmg = next(
            (
                damage
                for t in toks_tail
                if (damage := fmt.market_int(unicodedata.normalize("NFKC", t).removesuffix("%")))
                is not None
                and 1 <= damage <= 100
            ),
            None,
        )

        # 表中已标注 wm=False 的（逐把核对过），直接走「无类目」分支，省一次注定 400 的请求
        if info.get("wm") is False:
            return self._xh_no_category(name, slug, kind, platform)
        try:
            auctions = await self.client.wm_lich_auctions(slug, platform, lich_type=kind)
        except WarframeAPIError as exc:
            # 市场侧失败要说清原因（限速/网络），不能糊成「内部错误」
            logger.warning("玄骸拍卖查询失败（%s）：%s", slug, type(exc).__name__)
            return err_card(
                ui("lich.query_failed", error=public_error_text(exc)),
                ui("lich.query_failed_fix"),
                title=riven_quotes.listing_title(lich=True),
            )
        pool = fmt.market_auctions(auctions, riven=False)
        complete = len(pool) == len(auctions)
        pool = fmt.active_auctions(pool)
        has_buyouts = bool(pool)
        if want_eph:
            pool = [a for a in pool if (a.get("item") or {}).get("having_ephemera")]
        if elem_en:
            pool = [a for a in pool if (a.get("item") or {}).get("element") == elem_en]
        if min_dmg is not None:
            pool = [a for a in pool if int((a.get("item") or {}).get("damage") or 0) >= min_dmg]

        # 排序：**游戏在线优先**（能立刻交易）→ 伤害降序 → 一口价升序
        def _rank(a: dict):
            o = a.get("owner") or {}
            it = a.get("item") or {}
            on = fmt._ONLINE_RANK.get(o.get("status") or "offline", 3)
            price = a["buyout_price"]
            return (on, -int(it.get("damage") or 0), price)

        pool = sorted(pool, key=_rank)

        filters = []
        if elem_cn:
            filters.append(
                fmt.lich_element_name(elem_en)
                if uses_tc_pack()
                else elem_cn
                if not is_en()
                else str(elem_en).capitalize()
            )
        if min_dmg is not None:
            filters.append(ui("lich.filter_damage", min_dmg=min_dmg))
        if want_eph:
            filters.append(ui("lich.filter_ephemera"))
        rendered_filters = ""
        if filters:
            rendered_filters = (
                ", " + " · ".join(filters) if current_lang() == "en" else "，" + "·".join(filters)
            )
        count = len(pool)
        label = riven_quotes.listing_title(lich=True)
        if uses_tc_pack():
            title = f"{name} {label}（{count} 筆{rendered_filters}）"
        elif is_en():
            title = f"{name} {label} ({count} {'listing' if count == 1 else 'listings'}{rendered_filters})"
        else:
            title = f"{name} {label}（{count}条{rendered_filters}）"
        card = CardPage("xh", "auctions", "LICH LISTINGS", total=len(pool) if complete else None)
        if not pool:
            if self.client.lich_unsupported(slug):
                return self._xh_no_category(name, slug, kind, platform)
            elif not auctions:
                lines = [
                    ui("lich.no_listings"),
                    ui("lich.no_listings_fix"),
                ]
            elif complete and not has_buyouts:
                lines = [riven_quotes.no_buyouts()]
            else:
                filt_sep = " · " if current_lang() == "en" else "·"
                filt_txt = (
                    ui("lich.no_matching_filter", filters=filt_sep.join(filters)) if filters else ""
                )
                lines = [
                    ui("lich.no_matching_listings", filter=filt_txt),
                    ui("lich.no_matching_fix"),
                ]
            return Reply(
                title,
                lines,
                footer=fmt.fmt_platform_footer(platform, ui("lich.source")),
                semantic=CardSemantics((card,)),
            )
        lines = fmt.fmt_lich_table(
            pool,
            page=parsed.page,
            whisper_item=info.get("en") or slug.replace("_", " "),
            semantic=card,
        )
        capability = getattr(self, "_can_send_actions", None)
        return _listing_reply(
            title,
            lines,
            platform,
            ui("lich.source"),
            card,
            whisper=getattr(parsed, "whisper", False),
            can_actions=callable(capability) and capability(event),
            button_limit=8,
        )

    def _xh_no_category(self, name: str, slug: str, kind: str, platform: str) -> Reply:
        """WM 没有该武器的拍卖类目 —— 给**替代路径**，而不是只说「查不到」。

        ★ 2026-09-18 逐把核对过全部 47 把（`lich_weapons.json` 的 ``wm`` 字段）：
          30 把有类目、17 把没有（全部终幕 Coda + 5 把近战/异形信条）。
          用户看到「0 条」时最容易以为插件坏了，所以要写清「是市场没有，
          不是我们没查到」，并给出可操作的替代。
        """
        db = self.client._lich_db()
        has = sum(1 for r in db.values() if r.get("wm") is True)
        total = len(db)
        sibling_key = {
            "sister": "lich.line_sister",
            "lich": "lich.line_lich",
            "coda": "lich.line_coda",
        }.get(kind)
        sibling = ui(sibling_key) if sibling_key else ""
        example = (
            {
                "sister": "xh Tenet Arca Plasmor",
                "lich": "xh Kuva Ayanga",
                "coda": "xh Tenet Arca Plasmor",
            }.get(kind, "xh Tenet Arca Plasmor")
            if is_en()
            else {
                "sister": "xh 信条弧电离子枪",
                "lich": "xh 赤毒怒雷",
                "coda": "xh 信条弧电离子枪",
            }.get(kind, "xh 信条弧电离子枪")
        )
        return Reply(
            ui("lich.no_category_title", name=name),
            [
                ui("lich.no_category_reason", name=name),
                ui("lich.no_category_note", slug=slug, total=total, has=has, missing=total - has),
                ui("lich.alternatives"),
                ui("lich.alt_same_line", example=example),
                ui("lich.alt_site", kind=kind, slug=slug),
                ui("lich.alt_trade", sibling=sibling),
            ],
            footer=fmt.fmt_platform_footer(platform, ui("lich.source")),
        )

    async def _lich_slug_by_riven(self, q: str) -> Optional[str]:
        """黑话兜底：尝试从 riven 别名表取基础武器 slug 前缀匹配玄骸。"""
        hit = self.client.alias_lookup(q.lower(), "riven_items")
        return f"kuva_{hit.split('_prime')[0]}" if hit and hit.split("_prime")[0] else None

    async def _h_disposition(self, parsed, event, platform) -> Reply:
        """紫卡倾向查询。

        ★ 2026-10 DE 取消倾向：所有武器统一 ``RA.UNIFIED_DISPOSITION``（1.2）。表里的
        ``disposition`` 是取消前的旧值（wiki 静态表覆盖 WM，不再重抓），只用来告诉玩家
        已有紫卡数值缩放了多少（新值 = 旧值 × 1.2 / 原倾向）。
        """
        query = _riven_query_name(parsed.content_str)
        weapons = await self.client.wm_riven_weapons()
        unified = RA.UNIFIED_DISPOSITION
        head = ui(
            "riven.disposition.de_has_removed_riven_dispositions_all_weapons",
            unified=f"{unified:.2f}",
            dots=fmt._disp_dots(unified),
        )
        note = ui("riven.disposition.existing_riven_stats_are_unchanged_values_scale")
        if not query:
            old = sorted(
                [w for w in weapons if w.get("disposition")], key=lambda w: w["disposition"]
            )

            def _row(w: dict) -> str:
                return f"· {(_riven_name(w) if uses_tc_pack() else _disp_name(w))}　{w['disposition']:.2f}　×{unified / w['disposition']:.2f}"

            lines = [
                head,
                note,
                ui("riven.disposition.biggest_increases_top_8_lowest_old_disposition"),
                ui("riven.disposition.weapon_old_disp_value_scale"),
            ]
            lines += [_row(w) for w in old[:8]]
            lines += [ui("riven.disposition.biggest_decreases_top_5_highest_old_disposition")] + [
                _row(w) for w in old[::-1][:5]
            ]
            lines.append(ui("riven.disposition.for_one_weapon_dispo_weapon"))
            return Reply(
                ui("riven.disposition.riven_dispositions_unified_1_2"),
                lines,
                footer=fmt.fmt_platform_footer(platform),
            )
        hits, stage = matching.resolve_weapon_name(
            query, weapons, zh="zh", en="en", slug="url_name"
        )
        if not hits:
            # 紫卡黑话别名兜底（riven_items 词库），命中优先级低于官方名各层
            aurl = self.client.alias_lookup(query.lower(), "riven_items")
            if aurl:
                hits = [w for w in weapons if w.get("url_name") == aurl]
                stage = "alias"
        if not hits:
            if uses_tc_pack():
                close = await self.client.suggest_riven_weapons(query)
            else:
                close = (
                    matching.suggest_zh(query, weapons, zh="en", en="zh")
                    if is_en()
                    else matching.suggest_zh(query, weapons)
                )
            return err_card(
                ui("riven.disposition.weapon_not_found"),
                (ui("riven.weapon.suggestion_hint") if close else ui("riven.weapon.official_hint")),
                (ui("riven.disposition.did_you_mean"), ui("common.list_separator").join(close))
                if close
                else "",
                title=ui("riven.disposition.riven_disposition"),
            )
        logger.info("倾向武器解析完成，匹配 %d 项", len(hits))
        # 只报本体名（无变体意图）→ 列出全部变体家族（本体在前），
        # 对齐 Warframe Rabbit 的家族卡；显式变体查询（绝路p/赤毒沙皇）不展开
        if (
            len(hits) == 1
            and stage not in ("variant", "prime_prefix")
            and not matching.variant_intent_any(query)
            and not matching.variant_intent_any(hits[0].get("en", ""))
        ):
            fam = matching.family_of(hits[0], weapons)
            if len(fam) > 1:
                selected = hits[0]
                hits = [selected, *(w for w in fam if w["url_name"] != selected["url_name"])]
        # ★ 2026-09-27：Vandal/Wraith 这类变体在倾向数据里 group/riven_type 是
        #   空的（49 条）⇒ 类别列会空着。家族卡里用**家族内第一个有类别的成员**
        #   兜底（同一家族类别相同；不能取 hits[0] —— 家族排序把「MK1-布莱顿」
        #   这类 _is_base 认不出的变体排在了本体前面，取它只会拿到空值）。
        base_w = next((w for w in hits if (w.get("riven_type") or w.get("group"))), {})
        base_rt = base_w.get("riven_type", "")
        base_gp = base_w.get("group", "")

        def _cls(w: dict) -> str:
            rt, gp = w.get("riven_type", ""), w.get("group", "")
            if not rt and not gp:
                rt, gp = base_rt, base_gp
            if not rt and not gp and RA.kitgun_mode_class(w.get("en", ""), "", "") == "pistol":
                gp = "kitgun"
            if uses_tc_pack():
                return fmt.splice_class_name(RA.weapon_class(rt, gp))
            return fmt.riven_type_cn(rt, gp)

        def _scale(w: dict) -> str:
            d = float(w.get("disposition") or 0)
            return f"{d:.2f}　×{unified / d:.2f}" if d > 0 else "—　—"

        # 卡首答案：查询词对应的第一个（本体）；家族多于 1 个再列表（各自原倾向不同，缩放也不同）
        _h0 = hits[0]
        _d0 = float(_h0.get("disposition") or 0)
        lines = [
            ui(
                "riven.disposition.disposition",
                weapon=_riven_name(_h0) if uses_tc_pack() else _disp_name(_h0),
                unified=f"{unified:.2f}",
                dots=fmt._disp_dots(unified),
                category=_cls(_h0),
            ),
            ui(
                "riven.disposition.old_disposition_existing_riven_values",
                old_disposition=f"{_d0:.2f}",
                scale=f"{unified / _d0:.2f}",
            )
            if _d0 > 0
            else ui("riven.disposition.old_disposition_no_data"),
        ]
        if len(hits) > 1:
            lines.append(ui("riven.disposition.same_family_total", count=len(hits)))
            lines.append(ui("riven.disposition.weapon_old_disp_value_scale_category"))
            lines += [
                f"· {_riven_name(w) if uses_tc_pack() else _disp_name(w)}　{_scale(w)}　"
                # ★ 2026-09-24：带上 group —— WM 把曲翼枪械的 rivenType 也标成
                #   rifle（翠雀显示成「步枪」），group 才是准的（曲翼枪械/守护武器）
                f"{_cls(w)}"
                for w in hits[:8]
            ]
        lines.append(head)
        return Reply(
            ui(
                "riven.disposition.riven_disposition_detail",
                query=_riven_name(_h0) if uses_tc_pack() else query,
            ),
            lines,
            footer=fmt.fmt_platform_footer(platform),
        )

    # 「词条范围」的组合写法（不写组合默认 3正1负）
    # 键 = **_fold_combo 归一后**的写法：`2+1` / `2+1-` / `2+1负` 三者同义（3+1 同）。
    _DEFAULT_RANGE_COMBO = (3, 1)
    _RANGE_COMBOS = {
        "2+": (2, 0),
        "2+1": (2, 1),
        "2+1-": (2, 1),
        "2+1负": (2, 1),
        "2正": (2, 0),
        "2正1负": (2, 1),
        "3+": (3, 0),
        "3+1": (3, 1),
        "3+1-": (3, 1),
        "3+1负": (3, 1),
        "3正": (3, 0),
        "3正1负": (3, 1),
    }

    # 「紫卡融合」的武器类写法 → weapon_class 列名
    _SPLICE_CLASSES = {
        "步枪": "rifle",
        "霰弹": "shotgun",
        "霰弹枪": "shotgun",
        "手枪": "pistol",
        "副武": "pistol",
        "空战": "archgun",
        "曲翼": "archgun",
        "近战": "melee",
    }

    # 英文写法（只在「紫卡融合」参数解析处认，不进通用别名表）
    _SPLICE_CLASSES_EN = {
        "rifle": "rifle",
        "shotgun": "shotgun",
        "pistol": "pistol",
        "secondary": "pistol",
        "archgun": "archgun",
        "melee": "melee",
    }

    async def _h_riven_splice(self, parsed, event, platform) -> Reply:
        """紫卡融合 / 紫卡拼接：Riven Splicer 每个融合词条由哪两条原词条拼成（2026-10-24 用户）。

        用法：紫卡融合 [武器名 | 步枪/霰弹枪/手枪/空战/近战] [词条名]
        不带参数 = 全部 22 条配方；带武器（或武器类）只列该类能融合的；带词条只列含该词条的
        （作为原词条或融合结果都算）。
        """
        try:  # 服务器以包成员加载，相对导入才可靠（同 _h_riven_analysis）
            from .. import riven_analysis as RA
            from ..parser import _STAT_LOOKUP
        except ImportError:  # pragma: no cover - 本地直跑
            from core import riven_analysis as RA
            from core.parser import _STAT_LOOKUP

        cls = None
        scope = ""
        stat = None
        weapon_toks: list[str] = []
        for tok in _riven_filter_tokens(parsed.content or []):
            t = (tok or "").strip()
            if not t:
                continue
            if i18n.tc_commands() and (official_class := fmt.tc_splice_class(t)):
                cls, scope = official_class, fmt.splice_class_name(official_class, locale="tc")
                continue
            if t in self._SPLICE_CLASSES:
                cls = self._SPLICE_CLASSES[t]
                scope = t
                continue
            if t.lower() in self._SPLICE_CLASSES_EN:
                cls = self._SPLICE_CLASSES_EN[t.lower()]
                scope = t.capitalize()
                continue
            sid = _riven_stat_input(t, _STAT_LOOKUP)
            if sid and stat is None:
                stat = sid
                continue
            weapon_toks.append(t)
        if cls and uses_tc_pack():
            scope = fmt.splice_class_name(cls)
        query = _riven_query_name(" ".join(weapon_toks).strip())
        if query:
            try:
                weapon = await self.client.resolve_riven_weapon(query)
            except Exception:  # noqa: BLE001 - 认不出走下面的提示
                weapon = None
            if not weapon:
                tips = await self.client.suggest_riven_weapons(query)
                return err_card(
                    ui("riven.splice.no_riven_weapon_or_stat_found", query=query),
                    (
                        ui("riven.weapon.suggestion_hint")
                        if tips
                        else ui("riven.splice.search_hint")
                    ),
                    (ui("riven.disposition.did_you_mean"), ui("common.list_separator").join(tips))
                    if tips
                    else "",
                    title=ui("riven.splice.riven_splicing"),
                )
            cls = RA.weapon_class(weapon.get("riven_type", ""), weapon.get("group", ""))
            cls = RA.kitgun_mode_class(
                weapon.get("en") or weapon.get("zh") or "", cls, weapon.get("riven_type") or ""
            )
            name = (
                _riven_name(weapon)
                if uses_tc_pack()
                else (_disp_name(weapon) if is_en() else _riven_name(weapon))
            ) or query
            scope = ui("riven.splice.weapon_scope", name=name, category=fmt.splice_class_name(cls))
        recipes = RA.splice_recipes(cls, stat)
        title, lines = fmt.fmt_riven_splice(
            recipes,
            scope=scope,
            stat_zh=fmt._stat_name(stat, cls or "") if stat else "",
            cls=cls,
        )
        return Reply(
            title,
            lines,
            footer=fmt.fmt_platform_footer(platform, ui("riven.splice.riven_splicer_recipes")),
        )

    async def _h_riven_ranges(self, parsed, event, platform) -> Reply:
        """词条范围：按武器列出紫卡每条词条的卡面取值区间（只显示统一倾向 1.2）。

        用法：词条范围 武器名 [2+ | 2+1 | 2+1- | 3+ | 3+1 | 3+1-] [词条名…]
        不写组合默认 3正1负（`2+1` = `2+1-`，`3+1` = `3+1-`）；带上词条名就只列那几条。
        **按武器过滤**：该武器刷不出的词条不列（逐家族证据 > 武器自身推导 > 职业池）。
        """
        try:  # 服务器以包成员加载，相对导入才可靠（同 _h_riven_analysis）
            from .. import riven_analysis as RA
            from .. import riven_pools as RP
            from ..parser import _STAT_LOOKUP
        except ImportError:  # pragma: no cover - 本地直跑
            from core import riven_analysis as RA
            from core import riven_pools as RP
            from core.parser import _STAT_LOOKUP

        combo = self._DEFAULT_RANGE_COMBO
        stats: list[str] = []
        weapon_toks: list[str] = []
        bad_combo = ""
        for tok in _riven_filter_tokens(parsed.content or []):
            t = (tok or "").strip()
            if not t:
                continue
            nt = _riven_combo_token(t)
            if nt in self._RANGE_COMBOS:
                combo = self._RANGE_COMBOS[nt]
                continue
            if _COMBO_LIKE_RE.match(nt):
                # 认识不出但**长得像组合**：别再当武器名的一部分（维护者 2026-10-24）
                bad_combo = bad_combo or t
                continue
            sid = _riven_stat_input(t, _STAT_LOOKUP)
            if sid:
                stats.append(sid)
                continue
            weapon_toks.append(t)
        if bad_combo:
            return err_card(
                ui("riven.ranges.unknown_combo", bad_combo=bad_combo),
                ui("riven.ranges.only_3_1_3_2_1_2"),
                (
                    ui("common.usage"),
                    ui("riven.ranges.rivenranges_weapon_2_2_1_2_1"),
                ),
                title=ui("riven.ranges.riven_stat_ranges"),
            )
        query = _riven_query_name(" ".join(weapon_toks).strip())
        if not query:
            return err_card(
                ui("riven.ranges.no_weapon_name_given"),
                ui("riven.ranges.resend_as_rivenranges_weapon_combo_stat_names"),
                (
                    ui("common.usage"),
                    ui("riven.ranges.rivenranges_weapon_2_2_1_2_1"),
                ),
                title=ui("riven.ranges.riven_stat_ranges"),
            )
        item = await self.client.resolve_riven_weapon(query)
        if not item:
            return await self._wm_suggest(query)
        display = (
            _riven_name(item)
            if uses_tc_pack()
            else (_disp_name(item) if is_en() else _riven_name(item))
        ) or query
        cls = RA.weapon_class(item.get("riven_type") or "", item.get("group") or "")
        cls = RA.kitgun_mode_class(item.get("en", ""), cls, item.get("riven_type", ""))
        pool = RP.class_pool(cls)
        if not pool:
            return Reply(display, [ui("riven.splice.reason_pool_unavailable")])
        root, members = RP.family_members(item.get("en") or "", matching.family_index_snapshot())
        pos, unc = RP.available(cls, root, members, positive=True)
        neg, neg_unc = RP.available(cls, root, members, positive=False)
        # 融合词条单列一段（同一张卡最多 1 项）
        spliced = [s for s in pos if (pool.get(s) or {}).get("spliced")]
        pos = [s for s in pos if s not in spliced]
        only = [RA.stat_id_for_class(stat, cls) for stat in stats]
        dropped: list[str] = []
        if only:
            keep = set(only)
            avail = set(pos) | set(spliced) | set(neg)
            dropped = [fmt._stat_name(s, cls or "") for s in only if s not in avail]
            pos = [s for s in pos if s in keep]
            spliced = [s for s in spliced if s in keep]
            neg = [s for s in neg if s in keep]
        _unseen, _sv = RP.survey_unseen(root)
        title, lines = fmt.fmt_riven_ranges(
            display,
            cls,
            combo,
            pos,
            spliced,
            neg,
            unc,
            only=only,
            dropped=dropped,
            survey={"unseen": _unseen, **_sv},
            negative_unconfirmed=neg_unc,
            stat_multipliers=RA.weapon_stat_multipliers(item),
        )
        if cls == "rifle" and RA.class_estimated(
            item.get("riven_type") or "", item.get("group") or ""
        ):
            lines.insert(
                0,
                ui("riven.ranges.weapon_class_unknown_estimated_with_the_rifle"),
            )
        return Reply(
            title,
            lines,
            footer=fmt.fmt_platform_footer(platform, ui("riven.ranges.riven_stat_pool")),
        )

    def _riven_text_input(
        self, parsed, *, keep_weapon_spaces=False, target_args=None
    ) -> _RivenInput:
        """解析手输字段，使文字与图片共用后续的分析规则。"""
        rev = {v: k for k, v in RIVEN_STAT_ZH.items()}
        if i18n.tc_commands():
            rev.update(fmt.tc_riven_stat_aliases())
        disp_override = 0.0  # 手输倾向（倾向0.95 / @0.95 / d0.95）
        stats_pos: list[tuple[str, float]] = []
        stats_neg: list[tuple[str, float]] = []
        weapon_parts = []
        # 融合时还没选定的词条（卡面「？？？」）：正负未知，只计入词条数（2026-10-24）
        hidden = 0
        splice_unmatched_numeric: list[str] = []
        _stat_tok = r"([\u4e00-\u9fa5A-Za-z]{1,24}?)(\d+(?:\.\d+)?)"
        _en_neg = r"(?:negative|neg|curse)"
        _toks = list(_riven_filter_tokens([str(x).strip() for x in (parsed.content or [])]))
        negative_prefixes = ("负", _TC_NEGATIVE_MARK, "-", *tc_filter_tokens("wr", "neg_mark"))
        _pending_neg = False  # 英文独立的 neg / negative / curse 作用于下一个词条
        next_index = 0
        for _i, t in enumerate(_toks):
            if not t or _i < next_index:
                continue
            if target_args is not None:
                target, end = _target_argument(_toks, _i)
                if target:
                    target_args.extend(_toks[_i:end])
                    next_index = end
                    continue
            if re.fullmatch(r"[?？]{2,}", t):
                hidden += 1
                continue
            prefix = next(
                (
                    mark
                    for mark in sorted(negative_prefixes, key=len, reverse=True)
                    if t.startswith(mark)
                ),
                "",
            )
            neg = bool(prefix)
            body = t[len(prefix) :]
            if not neg:
                # 英文负词条前缀（与 wr 一致：neg / negative / curse）：
                # 紧贴 `negHeat45.8` / `neg-Heat45.8`，或独立 `neg Heat45.8`；
                # 去掉前缀后必须真能认出词条才算，否则原样当普通内容，不吞武器名
                m_en = re.fullmatch(_en_neg + r"[-_]?(?=[A-Za-z])(.+)", t, re.I)
                if m_en:
                    m_b = re.fullmatch(_stat_tok, m_en.group(1))
                    if m_b and self._stat_id_from_name(m_b.group(1), rev):
                        neg, body = True, m_en.group(1)
                if not neg and re.fullmatch(_en_neg, t, re.I) and _i + 1 < len(_toks):
                    m_b = re.fullmatch(_stat_tok, _toks[_i + 1])
                    if m_b and self._stat_id_from_name(m_b.group(1), rev):
                        _pending_neg = True
                        continue
                if _pending_neg:
                    neg, _pending_neg = True, False
            m_d = re.fullmatch(r"(?:倾向|d|@)(\d+(?:\.\d+)?)", t, re.I)
            if m_d:
                disp_override = float(m_d.group(1))
                continue  # 手输倾向覆盖（棱晶等变体 WM 没有数据）
            # ★ 2026-09-24：词条名放宽到 1~8 字（卡面原文「滑行攻击暴击几率」6 字，
            #   旧限 1~4 字会整条落到武器名里 → 负词条丢失、反推区间算错）
            # ★ 2026-10-02 上限 8→12 字：DE 卡面原文「的几率来获得连击数」是 9 字，
            #   旧限会让整条落进 weapon_name（静默丢词条 + 污染武器名）。
            # 派系词条可混用中英文（如「对Infested伤害」），只匹配汉字会误归武器名。
            m = re.fullmatch(r"([\u4e00-\u9fa5A-Za-z]{1,24}?)(\d+(?:\.\d+)?)", body)
            if m:
                sid = self._stat_id_from_name(m.group(1), rev)
                if sid:
                    (stats_neg if neg or RA.is_negative_only(sid) else stats_pos).append(
                        (sid, float(m.group(2)))
                    )
                    continue
            # 卡面格式可以占多个词元。仅采纳完整词名和数值，武器部分按原词元保留。
            for end in range(min(_i + 8, len(_toks)), _i, -1):
                phrase = " ".join(_toks[_i:end])
                if stat := _typed_card_stat(phrase, lambda name: self._stat_id_exact(name, rev)):
                    sid, value, negative = stat
                    (stats_neg if negative else stats_pos).append((sid, value))
                    next_index = end
                    break
                compact = re.fullmatch(
                    r"([\w ]+?)\s*(\d+(?:\.\d+)?)", " ".join((body, *_toks[_i + 1 : end]))
                )
                if end > _i + 1 and compact and (sid := self._stat_id_exact(compact[1], rev)):
                    (stats_neg if neg or RA.is_negative_only(sid) else stats_pos).append(
                        (sid, float(compact[2]))
                    )
                    next_index = end
                    break
            if next_index > _i:
                continue
            if m:
                splice_unmatched_numeric.append(t)
            if re.fullmatch(r"\d\+(?:\d)?", t):
                continue  # 3+1 之类的词条数标注，P/N 直接按实际词条算
            weapon_parts.append(t)

        # ★ 2026-10-02 反转词条自洽改判（用户照抄卡面时不会给后坐力写「负」前缀）：
        #   4 正 0 负且其中**恰有 1 条**反转词条 ⇒ 该条实为负面（卡面 `+` 号但
        #   收益为负）。旧流程被下面的词条数闸门拒收，用户拿到「词条数不对」。
        #   （卡面注脚统一在下方的「反转词条注脚」块生成，两条路径同文案。）
        if len(stats_pos) > 3 and not stats_neg:
            _inv = [(i, s) for i, s in enumerate(stats_pos) if RA.is_inverted(s[0])]
            if len(_inv) == 1:
                _i, _s = _inv[0]
                stats_pos.pop(_i)
                stats_neg.append(_s)

        supplied = " ".join(weapon_parts)
        canonical = _riven_query_name(supplied)
        weapon_name = (
            canonical
            if canonical != supplied
            else (" " if keep_weapon_spaces else "").join(weapon_parts)
        )
        return _RivenInput(
            weapon_name, stats_pos, stats_neg, hidden, disp_override, splice_unmatched_numeric
        )

    def _use_single_riven_ocr(self) -> bool:
        if (getattr(self, "cfg", None) or {}).get("riven_single_ocr") is not True:
            return False
        local = getattr(self, "local_ocr", None)
        if local is None:
            return True
        status = local.status()
        return riven_read_selection(True, status) == "single"

    @damage_engine.portable_operation
    async def _h_riven_traits(self, parsed, event, platform) -> Reply:
        """按武器列出词条推荐及出售参考。"""
        title = ui("riven.recommend.riven_reroll_suggestions")
        usage = ui("riven.recommend.riventraits_weapon_mode_3_1_2_1")
        cfg = dict(getattr(self, "cfg", {}) or {})
        service = getattr(self, "damage_engine", None)
        port = (
            damage_engine.portable_endpoint(cfg, service)
            if damage_engine.engine_ready(cfg, service)
            else 0
        )
        target = {}
        roll = "3+1-"
        arguments = []
        for token in parsed.content or ():
            folded = _fold_combo(token)
            tc_combo = _riven_combo_token(token)
            if tc_combo != folded:
                folded = tc_combo.replace("负", "-")
            if combo := _TRAIT_ROLLS.get(folded):
                roll = combo
            else:
                arguments.append(token)
        try:
            content, mode, _, _, options = _card_parameters(arguments, target=target)
        except riven_rating.CardError as exc:
            return err_card(str(exc), usage, title=title)
        query = tc_query_english(" ".join(content))
        choices = riven_rating.match_weapon(query)
        catalog = {}
        catalog_error = None
        if port and query:
            try:
                choices, catalog = await portable_riven.recommendation_weapons(
                    self, port, query, choices
                )
            except (
                damage_engine.EngineError,
                QueueUnavailable,
                KeyError,
                TypeError,
                ValueError,
            ) as exc:
                catalog_error = _recommendation_error(exc)
                if not choices:
                    return err_card(catalog_error, usage, title=title)
        if not choices:
            reason = (
                damage_engine.install_hint()
                if not port
                else ui("riven.recommend.check_the_weapon_name")
            )
            return err_card(reason, usage, title=title)
        lines = []
        on_solve = _progress_notice(self, event)
        for weapon in choices:
            wid = weapon["engine_id"]
            if len(choices) > 1:
                lines.append("◆ " + riven_rating.weapon_label(weapon))
            if catalog_error:
                lines.append("· " + catalog_error)
            elif found := catalog.get(wid):
                try:
                    row = await _recommendation_row(
                        self,
                        event,
                        port,
                        weapon,
                        found,
                        mode,
                        target,
                        options,
                        roll=roll,
                        on_solve=on_solve,
                    )
                    lines.extend(portable_riven.live_trait_lines(row, roll))
                except (
                    damage_engine.EngineError,
                    QueueUnavailable,
                    KeyError,
                    TypeError,
                    ValueError,
                ) as exc:
                    lines.append("· " + _recommendation_error(exc))
            elif port:
                lines.append(ui("riven.recommend.the_standalone_engine_does_not_support_this"))
            else:
                lines.append(damage_engine.install_hint())
            sale = await self.riven_sale.lookup(
                str(cfg.get("riven_sale_sheet_url") or ""),
                weapon,
                proxy=cfg.get("proxy") or None,
                allow_private=cfg.get("allow_private_urls") is True,
            )
            lines.extend(riven_sale.lines(sale))
        if len(choices) == 1:
            title += " · " + riven_rating.weapon_label(choices[0])
        return Reply(
            title,
            lines,
            footer=fmt.fmt_platform_footer(platform, ui("riven.recommend.reroll_suggestions")),
        )

    async def _no_riven_loadout(
        self, query, mode, target, options, port, event, platform, title, report
    ):
        query = tc_query_english(query)
        choices = riven_rating.match_weapon(query)
        catalog = {}
        if query:
            try:
                choices, catalog = await portable_riven.recommendation_weapons(
                    self, port, query, choices
                )
            except (
                damage_engine.EngineError,
                QueueUnavailable,
                KeyError,
                TypeError,
                ValueError,
            ) as exc:
                return report(_recommendation_error(exc))
        if not choices:
            return report(ui("riven.recommend.check_the_weapon_name_detail"))
        if len(choices) > 1:
            names = ui("common.list_separator").join(
                riven_rating.weapon_label(row) for row in choices
            )
            return report(ui("riven.recommend.specify_the_weapon_variant", names=names))
        (weapon,) = choices
        found = catalog.get(weapon["engine_id"])
        try:
            row = await _recommendation_row(
                self,
                event,
                port,
                weapon,
                found,
                mode,
                target,
                options,
                traits=False,
                on_solve=_progress_notice(self, event),
            )
            lines = await portable_riven.build_view(self, port, row)
            if mode is None and (row.get("evaluationScenario") or {}).get("incarnonCycle"):
                lines.extend(portable_riven.live_cycle_hint(weapon, found, require_analysis=False))
        except (
            damage_engine.EngineError,
            QueueUnavailable,
            KeyError,
            TypeError,
            ValueError,
        ) as exc:
            return report(_recommendation_error(exc))
        return Reply(
            f"{title} · {riven_rating.weapon_label(weapon)}",
            lines,
            footer=fmt.fmt_platform_footer(platform, ui("riven.recommend.reference_build")),
        )

    @damage_engine.portable_operation
    async def _h_loadout_recommend(self, parsed, event, platform) -> Reply:
        """按模式提供参考配装，带实卡时锁卡重搜。"""
        title = ui("riven.recommend.build_recommendations")
        usage = ui("riven.recommend.loadoutrecommend_weapon_mode_target_options_melee_uses")

        def report(reason):
            return err_card(str(reason), usage, title=title)

        if RA.has_upgrade_preview_lines(parsed.content):
            return Reply(raw_text=ui("riven.ocr.upgrade_preview"))

        cfg = dict(getattr(self, "cfg", {}) or {})
        service = getattr(self, "damage_engine", None)
        port = (
            damage_engine.portable_endpoint(cfg, service)
            if damage_engine.engine_ready(cfg, service)
            else 0
        )
        target = {}
        try:
            content, mode, rank, polarity, options = _card_parameters(parsed.content, target=target)
        except riven_rating.CardError as exc:
            return report(exc)
        typed = self._riven_text_input(replace(parsed, content=content), keep_weapon_spaces=True)
        has_image = self._event_has_image(event)
        has_card = (
            has_image
            or bool(typed.positive or typed.negative or typed.hidden or typed.disposition)
            or rank is not None
            or polarity is not None
        )
        if not port:
            return report(damage_engine.install_hint())
        if mode is None and has_card and not has_image:
            return report(ui("riven.recommend.specify_a_play_mode"))
        if typed.hidden:
            return report(ui("riven.recommend.provide_all_confirmed_card_traits"))
        if not has_card:
            return await self._no_riven_loadout(
                typed.weapon, mode, target, options, port, event, platform, title, report
            )
        if options or target:
            try:
                options = await _card_equipment(self, port, options)
                if target:
                    benchmark = await portable_riven.benchmark_options(self, port, target)
                    scenario = {**benchmark.pop("scenario", {}), **options.get("scenario", {})}
                    options.update(benchmark)
                    if scenario:
                        options["scenario"] = scenario
                options = damage_engine.with_portable_analysis_options({}, options)
            except (damage_engine.EngineError, QueueUnavailable) as exc:
                return report(_recommendation_error(exc))

        data = {}
        card_choices = ()
        if has_image:
            if typed.positive or typed.negative:
                return report(ui("riven.recommend.to_edit_a_trait_send_the_full"))
            read = await self._confirmed_riven_image(typed, event, platform)
            if isinstance(read, Reply):
                return read
            checked, data = read
            card_choices = riven_rating.match_weapon(checked.weapon)
            choices = riven_rating.related_weapons(card_choices)
            if typed.weapon:
                picked = {row["engine_id"] for row in riven_rating.match_weapon(typed.weapon)}
                choices = tuple(row for row in choices if row["engine_id"] in picked)
                if not choices:
                    return report(ui("riven.recommend.the_selected_weapon_does_not_match_this"))
            positive, negative = checked.positive, checked.negative
            if polarity is None:
                polarity = riven_rating.POLARITIES.get(str(data.get("polarity") or "").lower())
        else:
            if not typed.positive:
                return report(ui("riven.recommend.attach_a_riven_or_enter_all_of"))
            choices = riven_rating.match_weapon(typed.weapon)
            positive, negative = typed.positive, typed.negative

        if not choices:
            return report(ui("riven.recommend.check_the_weapon_name_detail"))
        automatic = has_image and not typed.weapon
        if len(choices) > 1 and not automatic:
            options = ui("common.list_separator").join(
                riven_rating.weapon_label(row) for row in choices
            )
            return report(ui("riven.recommend.specify_the_weapon_variant_detail", options=options))

        if not has_image:
            mode = mode or "base"
        try:
            _, catalog = await portable_riven.recommendation_weapons(
                self, port, typed.weapon, choices
            )
        except (
            damage_engine.EngineError,
            QueueUnavailable,
            KeyError,
            TypeError,
            ValueError,
        ) as exc:
            return report(_recommendation_error(exc))

        scopes = []
        mode_error = None
        for weapon in choices:
            found = catalog.get(weapon["engine_id"])
            try:
                label, scope, scenario = portable_riven.recommendation_mode(weapon, found, mode)
            except portable_riven.CoverageUnavailable as exc:
                if mode is not None:
                    mode_error = exc
                continue
            if mode is None and label != "cycle" and weapon["category"] != "Melee":
                scopes.extend(
                    (weapon, label, scope, {})
                    for label, scope in portable_riven.weapon_modes(
                        weapon["engine_id"], found, None
                    )
                )
            else:
                scopes.append((weapon, label, scope, scenario))

        def no_card_coverage():
            return report(ui("riven.recommend.build_recommendations_with_a_riven_are_unavailable"))

        if not scopes:
            return report(mode_error) if mode_error else no_card_coverage()
        if typed.unmatched:
            return report(ui("riven.recommend.check_the_unrecognised_traits"))
        if rank is None:

            def magnitudes(rows):
                return [
                    (
                        sid,
                        RA.faction_mult_to_mag(value)[0]
                        if sid.startswith("damage_vs_") and RA.is_faction_mult(value)
                        else value,
                    )
                    for sid, value in rows
                ]

            inference = RA.infer_riven_rank(
                positive if has_image else magnitudes(positive),
                negative if has_image else magnitudes(negative),
                observed_rank=data.get("rank"),
                pips_count=data.get("_single_card_pips"),
                drain=data.get("drain"),
                drain_color=data.get("drain_color"),
                mastery_rank=data.get("mastery_rank"),
                equipped=data.get("equipped"),
                source_disposition=typed.disposition or None,
                **riven_rating.rank_context((card_choices or choices)[0]),
            )
            if inference.status != "resolved":
                return report(inference.message_for_locale())
            rank = inference.rank
        on_solve = _progress_notice(self, event)

        def trial_context(trial_mode, scenario):
            trial_options = options
            if scenario:
                trial_options = {**options, "scenario": {**options.get("scenario", {}), **scenario}}
            return portable_riven.weapon_benchmark_options(trial_options, trial_mode[0], target)

        async def compute(weapon, trial_mode, scenario):
            card = riven_rating.typed_card(
                weapon, positive, negative, rank, polarity, faction_magnitudes=has_image
            )
            trial_options = trial_context(trial_mode, scenario)
            result = None
            if has_image:
                trial_options = {"exilus": {"mode": "auto"}, **trial_options}
                # 多个候选统一比较 DPS，单一满阶截图可直接走 KPM 配装搜索。
                if rank == 8 and len(scopes) == 1:
                    try:
                        result = await portable_riven.build_riven(
                            self,
                            event,
                            port,
                            trial_mode,
                            card,
                            polarity,
                            catalog[weapon["engine_id"]],
                            source_disposition=typed.disposition or None,
                            options=trial_options,
                            on_solve=on_solve,
                        )
                    except (damage_engine.EngineTimeout, damage_engine.EngineUnreachable):
                        raise
                    except (damage_engine.EngineBuildError, KeyError, TypeError, ValueError) as exc:
                        logger.debug("满级紫卡配装改用分析接口：%s", type(exc).__name__)
            if result is None:
                result = await portable_riven.analyze(
                    self,
                    event,
                    port,
                    trial_mode,
                    card,
                    polarity,
                    source_disposition=typed.disposition or None,
                    on_solve=on_solve,
                    **({"options": trial_options} if trial_options else {}),
                )
            if "enemy" in target and target["enemy"] is None:
                result = {
                    **result,
                    "evaluationTarget": {
                        **result["evaluationTarget"],
                        "enemyName": target["faction"],
                    },
                }
            score = result["scoringValues"]["actual"]
            if result["searchWork"]["limited"] and len(scopes) > 1:
                raise damage_engine.EngineBuildError(
                    ui("riven.recommend.search_incomplete_output_could_not_be_compared")
                )
            if not math.isfinite(score) or score < 0:
                raise ValueError("invalid build score")
            return score, result

        groups = {}
        error = None
        incomplete = False
        unsupported = 0
        for weapon, label, trial_mode, scenario in scopes:
            try:
                score, result = await compute(weapon, trial_mode, scenario)
                context = portable_riven.comparison_context(
                    result, catalog.get(weapon["engine_id"]), label
                )
            except QueueUnavailable as exc:
                error = exc
                incomplete = True
                break
            except portable_riven.CoverageUnavailable:
                unsupported += 1
                continue
            except damage_engine.EngineError as exc:
                error = exc
                incomplete = True
                continue
            except (KeyError, TypeError, ValueError):
                incomplete = True
                continue
            groups.setdefault(context, []).append((score, weapon, result))
        failed = ui("riven.recommend.a_build_matching_this_card_and_mode")
        if not groups:
            if unsupported == len(scopes):
                return no_card_coverage()
            return report(_recommendation_error(error) if error else failed)
        preferred_mode = mode or (
            "cycle" if any(key[0][0] == "cycle" for key in groups) else "base"
        )
        context = min(
            groups,
            key=lambda key: (
                key[0][0] != preferred_mode,
                -len({row["engine_id"] for _, row, _ in groups[key]}),
            ),
        )
        group = groups[context]
        _, weapon, result = max(group, key=lambda item: item[0])
        compared = {row["engine_id"]: row for _, row, _ in group}
        try:
            lines = await portable_riven.build_view(self, port, result, with_riven=True)
        except (damage_engine.EngineError, KeyError, TypeError, ValueError):
            return report(failed)
        if len(compared) > 1:
            names = " / ".join(row["zh"] or row["name"] for row in compared.values())
            names_en = " / ".join(row["name"] for row in compared.values())
            lines.insert(
                1,
                ui(
                    "riven.recommend.highest_dps_build_among_tested_variants",
                    count=len(compared),
                    variants=(
                        ui("common.list_separator").join(
                            riven_rating.weapon_label(row) for row in compared.values()
                        )
                        if uses_tc_pack()
                        else ui("riven.loadout.variant_name_pair", zh_name=names, en_name=names_en)
                    ),
                ),
            )
        if len(groups) > 1:
            lines.append(ui("riven.recommend.candidates_used_different_scenarios_or_attack_forms"))
        if incomplete:
            lines.append(ui("riven.recommend.some_candidates_did_not_finish"))
        if unsupported:
            lines.append(ui("riven.recommend.riven_search_is_unavailable_for_some_candidates"))
        if mode is None and context[0][0] == "cycle":
            lines.extend(portable_riven.live_cycle_hint(weapon, catalog[weapon["engine_id"]]))
        return Reply(
            f"{title} · {riven_rating.weapon_label(weapon)}",
            lines,
            footer=fmt.fmt_platform_footer(platform, ui("riven.recommend.built_around_your_riven")),
        )

    async def _h_riven_analysis(self, parsed, event, platform) -> Reply:
        """紫卡文字或截图的常规指令入口。"""
        if RA.has_upgrade_preview_lines(parsed.content):
            return Reply(raw_text=ui("riven.ocr.upgrade_preview"))
        started = time.perf_counter()
        capability = getattr(self, "_can_send_actions", None)
        can_actions = callable(capability) and capability(event)
        target_args = []
        try:
            typed = self._riven_text_input(parsed, target_args=target_args)
        except riven_rating.CardError as exc:
            return err_card(
                str(exc),
                ui("riven.analysis.enter_vs_enemy_or_use_benchmark"),
                title=ui("riven.analysis.riven_analysis"),
            )
        if typed.weapon and (typed.positive or typed.negative):
            return await self._finish_riven_analysis(
                typed, None, platform, can_actions, started, target_args=target_args
            )
        # —— 图片识别路径 ——
        if not self._event_has_image(event):
            reply = err_card(
                ui("riven.analysis.no_weapon_name_or_stat_values_given"),
                ui("riven.analysis.fill_in_the_usage_and_resend_or"),
                (
                    ui("common.usage"),
                    ui("riven.analysis.rivenanalysis_weapon_stat_value_prefix_a_negative"),
                ),
                ui("riven.analysis.example_rivenanalysis", example=_analysis_example()),
                title=ui("riven.analysis.riven_analysis"),
            )
            if can_actions:
                reply.actions.append(
                    Action(
                        ui("riven.analysis.send_example"),
                        ui("riven.analysis.rivenanalysis", example=_analysis_example()),
                        mode="fill",
                    )
                )
            return reply
        data = await self._read_riven_image(typed, event, platform, can_actions, started)
        if isinstance(data, Reply):
            return data
        return await self._finish_riven_analysis(
            typed, data, platform, can_actions, started, target_args=target_args
        )

    async def _confirmed_riven_image(self, typed, event, platform):
        chain = getattr(getattr(event, "message_obj", None), "message", None) or []
        if sum(type(part).__name__ == "Image" for part in chain) > 1:
            return Reply(raw_text=ui("riven.analysis.attach_one_riven_screenshot"))
        blank = replace(typed, weapon="")
        started = time.perf_counter()
        data = await self._read_riven_image(blank, event, platform, False, started, for_search=True)
        if isinstance(data, Reply):
            return data
        checked = await self._finish_riven_analysis(
            blank, data, platform, False, started, check_only=True, for_search=True
        )
        return checked if isinstance(checked, Reply) else (checked, data)

    async def _read_riven_image(
        self, typed, event, platform, can_actions, started, *, for_search=False
    ):
        from .. import riven_ocr_reader as reader

        _gate, sender = self._vision_gate(event, ui("riven.analysis.riven_scan"), task="riven")
        if _gate is not None:
            return _gate
        with _vision_request(self, event, "riven", sender) as request:
            data = await self._recognize_riven_image(
                typed, event, platform, can_actions, started, for_search
            )
            if request.denied and (not data or isinstance(data, Reply)):
                return Reply(raw_text=ui("vision.budget_exhausted"))
            if isinstance(data, Reply):
                return data
            if not data:
                return err_card(
                    ui("riven.analysis.image_recognition_failed_vision_channel_unavailable_or"),
                    ui("riven.analysis.send_it_in_text_form_instead_rivenanalysis"),
                    title=ui("riven.analysis.riven_analysis"),
                )
            if reader.has_upgrade_preview(data):
                return Reply(raw_text=ui("riven.ocr.upgrade_preview"))
            local_result = data.get("_local_ocr")
            if isinstance(local_result, dict):
                state = local_result.get("state", local_result.get("recognition_state"))
                if state != "accepted":
                    local_lines = data.get("lines") or []
                    local_weapon = data.get("weapon") or ui("riven.analysis.unconfirmed")
                    if state == "partial" and local_lines:
                        trace = local_result.get("trace") or {}
                        positive, negative = (
                            trace.get("parser_positive", []),
                            trace.get("parser_negative", []),
                        )
                        hint = ""
                        if (
                            trace.get("parser_legal") is True
                            and not trace.get("notes")
                            and trace.get("semantic_coverage_complete") is True
                            and len(positive) + len(negative) == len(local_lines)
                        ):
                            hint = _tc_weapon_hint(local_weapon, positive, negative)
                        return Reply(
                            raw_text="\n".join(
                                [
                                    ui("riven.analysis.local_riven_ocr_please_check_the_result"),
                                    ui("riven.analysis.weapon", local_weapon=local_weapon),
                                    *[str(line) for line in local_lines[:8]],
                                    *([hint] if hint else []),
                                    ui(
                                        "riven.analysis.after_checking_send_it_as_text_rivenanalysis"
                                    ),
                                ]
                            )
                        )
                    return err_card(
                        ui("riven.analysis.local_riven_ocr_could_not_finish"),
                        str(
                            (local_result.get("message") if not uses_tc_pack() else None)
                            or ui("riven.analysis.check_the_local_environment_models_and_resources")
                        ),
                        title=ui("riven.analysis.riven_analysis"),
                    )
            request.succeeded = True
            return data

    async def _recognize_riven_image(
        self, typed, event, platform, can_actions, started, for_search
    ):
        from .. import riven_ocr_reader as reader

        # 每请求独立占位；同人同会话在冷却关闭时也不能折叠计数或提前释放别人席位。
        _busy_key = object()
        try:
            with _vision_slot(self, _busy_key):
                imgs = await self._image_data_urls(event)
                if not imgs:
                    raise _ImageRejected("download")
                cfg = getattr(self, "cfg", None) or {}
                single_ocr = cfg.get("riven_single_ocr")
                local = getattr(self, "local_ocr", None)
                mode = riven_read_selection(
                    single_ocr,
                    local.status() if local is not None else _LOCAL_STATUS_ABSENT,
                    cfg.get("riven_local_cloud_fallback"),
                )

                async def validate(observation):
                    # 单渠道原文可保留为待确认提示，本地已采信结果仍须通过完整校验。
                    options = {"validating_transcript": True} if mode == "single" else {}
                    return await self._finish_riven_analysis(
                        typed,
                        observation,
                        platform,
                        can_actions,
                        started,
                        check_only=True,
                        for_search=for_search,
                        **options,
                    )

                rejected_state = None
                if mode == "local_fallback":
                    data = await self._extract_riven_from_image(imgs[0], read_properties=for_search)
                    if reader.has_upgrade_preview(data):
                        return Reply(raw_text=ui("riven.ocr.upgrade_preview"))
                    observed = (data or {}).get("_local_ocr") or {}
                    state = observed.get("state", observed.get("recognition_state"))
                    if state != "invalid_config":
                        if state == "accepted":
                            checked = await validate(data)
                            if isinstance(checked, reader.Fields) and not isinstance(
                                checked, Reply
                            ):
                                return data
                        rejected_state = state or "rejected"
                        mode = "single" if single_ocr is True else "dual"

                if mode == "single":
                    # 单模型模式须显式配置紫卡主读，绝不自动枚举或借用其它任务渠道。
                    provider_id = self._vision_route_value("vision_provider_id_riven")
                    provider = self._try_get_provider(provider_id) if provider_id else None
                    data, reason = await reader.read(
                        provider, imgs[0], validate, self._RIVEN_LINE_PROMPT
                    )
                    if reason:
                        return Reply(raw_text=reader.reason_message(reason))
                    if for_search and data:
                        data["_single_card_pips"] = await self._detect_single_card_pips(imgs[0])
                elif rejected_state is not None:
                    data = await self._extract_riven_from_image(
                        imgs[0], read_properties=for_search, skip_local=True
                    )
                elif mode != "local_fallback":
                    if for_search:
                        data = await self._extract_riven_from_image(imgs[0], read_properties=True)
                    else:
                        data = await self._extract_riven_from_image(imgs[0])
                if data and rejected_state is not None:
                    data.setdefault("_recognition", {}).update(
                        local_fallback=True, local_rejected_state=rejected_state
                    )
        except _ImageRejected as exc:
            return Reply(raw_text=exc.player_message())
        return data

    async def _finish_riven_analysis(
        self,
        typed,
        data,
        platform,
        can_actions,
        started,
        *,
        check_only=False,
        for_search=False,
        validating_transcript=False,
        target_args=(),
    ):
        """校验和正式分析走同一入口。校验到完整性闸门为止，仅最终结果查询行情。"""

        weapon_name, disp_override, hidden = typed.weapon, typed.disposition, typed.hidden
        stats_pos, stats_neg = list(typed.positive), list(typed.negative)
        splice_unmatched_numeric = typed.unmatched
        splice_input_incomplete = False
        inverted_note = ""
        source_note = ""
        image_data = data
        stat_name_matches: list[dict] = []

        def pending_image(reason: str, candidates=()) -> Reply:
            original = {key: image_data.get(key) for key in ("weapon", "positive", "negative")}
            rows = [
                ui("riven.analysis.riven_recognition_result_needs_checking_it_has"),
                reason,
                ui("riven.analysis.raw_recognition_structure")
                + json.dumps(original, ensure_ascii=False),
            ]
            original_lines = image_data.get("lines")
            _lines_head = ui("riven.analysis.line_by_line_text")
            if isinstance(original_lines, str) and original_lines:
                rows.extend([_lines_head, *original_lines.splitlines()])
            elif isinstance(original_lines, (list, tuple)) and original_lines:
                rows.extend([_lines_head, *map(str, original_lines)])
            if candidates:
                rows.append(ui("riven.analysis.candidates_inferred_by_code_please_confirm"))
                rows.extend(candidates)
            rows.append(
                ui("riven.analysis.check_the_original_image_then_send_loadoutrecommend")
                if for_search
                else ui("riven.analysis.please_check_the_original_image_then_send")
            )
            return Reply(raw_text="\n".join(rows))

        _ai_name = _ai_raw = ""
        unconfirmed_name = False
        nearmiss_note = ""
        if data is not None:
            evidence = await _read_riven_image_evidence(
                self, typed, data, for_search, pending_image
            )
            if isinstance(evidence, Reply):
                return evidence
            weapon_name = evidence.title.weapon
            _ai_name, _ai_raw = evidence.title.recognized, evidence.title.raw
            unconfirmed_name = evidence.title.uncertain
            stats_pos, stats_neg, hidden = evidence.positive, evidence.negative, evidence.hidden
            _splice_sem_count = evidence.semantic_count
            stat_name_matches = evidence.matches
            source_note, nearmiss_note = evidence.source, evidence.title_note
            recognition = evidence.details

        count_cands = RA.count_candidates(len(stats_pos), len(stats_neg), hidden)
        if not count_cands or not (stats_pos or stats_neg):
            return err_card(
                ui(
                    "riven.analysis.invalid_stat_counts",
                    positive=len(stats_pos),
                    negative=len(stats_neg),
                    hidden=(ui("riven.analysis.hidden_count", count=hidden) if hidden else ""),
                ),
                ui("riven.analysis.check_the_stat_count_and_resend_prefix"),
                title=ui("riven.analysis.riven_analysis"),
            )
        # ★ 2026-10-02 重复词条检测：紫卡同一条词条**不会出现两次**；出现两次
        #   几乎必是模型读改字（线上实证：`+44.9% ⚡电击伤害` 被两个渠道都读成
        #   「暴击伤害」）。不静默：卡面明确标注并请重发核对 —— 错的那行会给出
        #   一段看似正常的区间，最容易误导配卡决策。
        _all_stats = stats_pos + stats_neg
        if (disp_override is not None and not math.isfinite(disp_override)) or any(
            not math.isfinite(v) for _, v in _all_stats
        ):
            reason = ui("riven.splice.reason_invalid_value")
            if image_data is not None:
                return pending_image(reason)
            return err_card(reason, ui("riven.analysis.fill_in_the_usage_and_resend_or"))
        _dup_ids = sorted(
            {sid for sid, _ in _all_stats if sum(1 for s2, _v in _all_stats if s2 == sid) > 1}
        )
        if unconfirmed_name and not hidden and not _dup_ids:
            if hint := _tc_weapon_hint(weapon_name, stats_pos, stats_neg):
                if validating_transcript:
                    from ..riven_ocr_reader import Fields

                    # 转录可交给最终回复展示候选；具体武器仍待玩家确认。
                    return Fields(stats_pos, stats_neg, hidden)
                return pending_image(hint)
        if for_search:
            if unconfirmed_name:
                return pending_image(ui("riven.analysis.please_provide_the_weapon_name"))
            if hidden or _dup_ids:
                return pending_image(
                    ui("riven.analysis.check_hidden_or_duplicate_traits_and_resend")
                )
            from ..riven_ocr_reader import Fields

            return Fields(stats_pos, stats_neg, hidden, weapon_name)
        if _dup_ids:
            logger.warning("紫卡识别到重复词条：%s（共 %d 条）", _dup_ids, len(_all_stats))
        # ★ 2026-10-02 反转词条注脚（两条路径都要解释）：图片路径由 vision 按
        #   符号自动归负、人工输入由上面的自洽改判处理。行内**保留卡面符号**并
        #   带「卡面+号·负面」标签（见 fmt_riven_analysis），这里再解释机理，
        #   后坐力增加属于负面效果，后坐力减少属于正面效果。
        if not inverted_note:
            if any(RA.is_inverted(s) for s, _ in stats_neg):
                inverted_note = ui(
                    "riven.analysis.is_an_inverted_stat_a_sign_more",
                    recoil=game_label("/Lotus/Language/Labels/WEAPON_RECOIL", "后坐力", "Recoil"),
                )
            elif any(RA.is_inverted(s) for s, _ in stats_pos):
                inverted_note = ui(
                    "riven.analysis.is_an_inverted_stat_a_sign_less",
                    recoil=game_label("/Lotus/Language/Labels/WEAPON_RECOIL", "后坐力", "Recoil"),
                )
        # 具体武器缺失的类别标题：保留已核对转录，不猜具体武器、不输出评级/行情。
        # 沿用类别字典，任何类别均适用；不按截图或拉丁词缀识别测试样本。
        if image_data is not None and weapon_name.strip() in RA.RIVEN_CATEGORY_LABELS:
            recognition["weapon_status"] = "category_only"
            if check_only:
                from ..riven_ocr_reader import Fields

                return Fields(stats_pos, stats_neg, hidden)
            transcription = {
                "category": weapon_name.strip(),
                "positive": list(stats_pos),
                "negative": list(stats_neg),
                "hidden": hidden,
            }
            reply = Reply(
                ui("riven.analysis.riven_scan_detail"),
                [
                    ui("riven.analysis.card_category", category=weapon_name.strip()),
                    ui("riven.analysis.the_exact_weapon_is_unconfirmed_stats_are"),
                    *[f"· {row}" for row in image_data.get("lines", [])],
                ],
            )
            reply.riven_transcription = transcription
            return reply
        if len(matching.riven_tc_ids(weapon_name.strip())) > 1:
            message = ui("riven.analysis.please_provide_the_weapon_name")
            if image_data is not None:
                return pending_image(message)
            return err_card(message, ui("riven.weapon.official_hint"))
        resolved = await _resolve_riven_weapon(
            self.client,
            typed,
            image_data,
            weapon_name,
            _ai_name,
            _ai_raw,
            unconfirmed_name,
            stats_pos,
            stats_neg,
            count_cands,
            pending_image,
        )
        if isinstance(resolved, Reply):
            return resolved
        weapon, cls, matched_note = resolved
        nearmiss_note = matched_note or nearmiss_note
        dup_note = (
            ui(
                "riven.analysis.duplicate_stats",
                stats=ui("common.list_separator").join(fmt._stat_name(s, cls) for s in _dup_ids),
            )
            if _dup_ids
            else ""
        )
        # ★ 2026-10-22：类别**推不出**时不再静默 —— 卡面明说按步枪估算（此前 13 把
        #   变体/形态条目被静默按步枪列算了很久）。判据：最终仍是步枪列**且**
        #   group/riven_type 都命不中表；kitgun 形态行虽也空字段，但上面那步已按
        #   腔体给了手枪列 ⇒ 不会被误报。
        class_est_note = (
            ui("riven.analysis.weapon_class_unknown_estimated_with_the_rifle")
            if cls == "rifle"
            and RA.class_estimated(weapon.get("riven_type", ""), weapon.get("group", ""))
            else ""
        )
        # 倾向：DE 已统一（RA.UNIFIED_DISPOSITION）；手输覆盖仍保留作逃生口。
        # 游戏内紫卡不显示倾向数值，LLM 从卡面"读倾向"只会把内融值之类的
        # 数字当倾向（教训：49 → 区间爆表），所以永远不采信 LLM。
        # 表里的 disposition 是取消前的旧值，只用于识别旧截图。
        legacy_disp = float(weapon.get("disposition") or 0)
        disp = disp_override or RA.UNIFIED_DISPOSITION
        name = (
            _riven_name(weapon)
            if uses_tc_pack()
            else _disp_name(weapon)
            if is_en()
            else weapon.get("zh") or weapon.get("en") or weapon["url_name"]
        )
        mother_name = name
        stat_multipliers = RA.weapon_stat_multipliers(weapon)
        stats_pos, stats_neg, counts, hidden, decimal_fix = _riven_decimal_candidates(
            stats_pos,
            stats_neg,
            count_cands,
            hidden,
            cls,
            disp,
            stat_multipliers,
            from_image=image_data is not None,
        )
        if image_data is not None and decimal_fix:
            recognition = image_data.setdefault("_recognition", {})
            if isinstance(recognition, dict):
                recognition["numeric_candidates"] = list(decimal_fix)
            return pending_image(
                ui("riven.analysis.the_range_hints_at_a_possible_decimal"),
                decimal_fix,
            )
        if image_data is not None:
            # 语义JSON可合法地遗漏整行；本身没有截图覆盖的观测分母。
            # 不按武器/数值/卡ID猜漏项，也不因达到2~3正的合法计数而自证完整。
            observed_lines = image_data.get("lines")
            has_observed_lines = isinstance(observed_lines, (list, tuple, str)) and bool(
                observed_lines
            )
            recognition["image_integrity"] = {
                "status": "line_observation_available" if has_observed_lines else "unconfirmed",
                "semantic_rows": _splice_sem_count,
                "evidence": "recorded_line_observation" if has_observed_lines else None,
                "reason": "line_observation_retained"
                if has_observed_lines
                else "semantic_json_has_no_observation_denominator",
                "image_accuracy_verified": False,
            }
            if not has_observed_lines:
                return pending_image(
                    ui("riven.analysis.only_the_semantic_stat_table_exists_without")
                )
        if disp_override:
            name = weapon_name.strip() or name
        decision = await _riven_disposition(
            self.client,
            weapon,
            stats_pos,
            stats_neg,
            counts,
            hidden,
            cls,
            disp,
            disp_override,
            mother_name,
            legacy_disp,
            stat_multipliers,
        )
        counts, verdict, infer_note = decision.counts, decision.verdict, decision.note
        neg_fix_note, hidden_fix_note = decision.missing_negative, decision.missing_positive
        disp_note = decision.manual_note
        if image_data is not None and (neg_fix_note or hidden_fix_note):
            recognition["completeness_candidates"] = {
                "source": "numeric_feasibility_inference",
                "counts_candidate": list(counts),
                "adopted": False,
                "notes": [n for n in (neg_fix_note, hidden_fix_note) if n],
            }
            return pending_image(ui("riven.analysis.the_value_relationships_hint_at_more_unread"))

        if check_only:
            from ..riven_ocr_reader import Fields

            return Fields(stats_pos, stats_neg, hidden, weapon.get("en", ""))

        splice_preview, price_input_ok = _riven_splice_details(
            weapon,
            stats_pos,
            stats_neg,
            cls,
            disp,
            hidden,
            class_est_note,
            decision,
            splice_unmatched_numeric,
            splice_input_incomplete,
            stat_multipliers,
        )

        # 提示分流（2026-10-11 卡片改版）：需要用户行动的（重发 / 核对）进 ⚠ 警示；
        #   其余说明合并成一条注脚；来源（图片识别）进页脚。
        def _needs_action(t: str) -> bool:
            return "⚠" in t or "请带变体" in t or "请核对" in t or "请重发" in t

        _cands_n = [infer_note, neg_fix_note, hidden_fix_note, dup_note, class_est_note]
        warns = [t for t in _cands_n if t and _needs_action(t)]
        normalized_names = []
        selected_ids = {sid for sid, _ in stats_pos + stats_neg}
        for match in stat_name_matches:
            if match.get("sid") in selected_ids and match.get("method") in {
                "one_edit",
                "contained_alias",
            }:
                label = (
                    ui("riven.analysis.one_letter_near_match")
                    if match["method"] == "one_edit"
                    else ui("riven.analysis.text_contains_the_full_stat_name")
                )
                note = ui(
                    "riven.analysis.normalized_trait_name",
                    raw_name=match["raw_name"],
                    label=label,
                    stat=fmt._stat_name(match["sid"], cls),
                )
                if note not in normalized_names:
                    normalized_names.append(note)
        infos = [
            t
            for t in (
                ui("riven.analysis.stat_names_normalized_by_code")
                + ui("common.detail_separator").join(normalized_names)
                if normalized_names
                else "",
                nearmiss_note,
                infer_note if infer_note and not _needs_action(infer_note) else "",
                disp_note,
                inverted_note,
                (
                    ui("riven.analysis.decimal_point_corrected_not_read_from_the")
                    + ui("common.list_separator").join(decimal_fix)
                )
                if decimal_fix
                else "",
            )
            if t
        ]
        price_ref = None
        if price_input_ok and not dup_note:
            price_ref = await self._riven_analysis_price(
                weapon, list(stats_pos), list(stats_neg), platform
            )
        analysis_kw = dict(
            verdict=verdict,
            warns=warns,
            infos=infos,
            counts=counts,
            hidden=hidden,
            splice=splice_preview,
            price=price_ref,
            stat_multipliers=stat_multipliers,
        )
        title, lines = fmt.fmt_riven_analysis(
            name,
            disp,
            cls,
            stats_pos,
            stats_neg,
            splice_limit=fmt.SPLICE_FIRST_ROWS,
            **analysis_kw,
        )
        logger.info(
            "紫卡分析耗时 %.0f ms（含识别/查询/计算）",
            (time.perf_counter() - started) * 1000,
        )
        reply = Reply(
            title,
            lines,
            footer=fmt.fmt_platform_footer(
                platform,
                (f"{source_note.strip('（）()')} · " if source_note else "")
                + ui(
                    "riven.analysis.de_stat_base_value_formula_disposition_unified",
                    disposition=f"{RA.UNIFIED_DISPOSITION:g}",
                ),
            ),
        )
        return _riven_analysis_actions(
            self,
            reply,
            weapon,
            can_actions,
            target_args,
            name,
            disp,
            cls,
            stats_pos,
            stats_neg,
            analysis_kw,
            price_ref,
            splice_preview,
            title,
            lines,
        )

    async def _riven_analysis_price(
        self, weapon: dict, stats_pos: list, stats_neg: list, platform: str
    ) -> Optional[dict]:
        """完整观测词条的一口价参考；正负名称与条数须完全对齐。

        只做一次完整条件查询，禁止去条件回退和自动重试；家族解析和查询
        共用独立时间预算。数值、洗卡次数不作为同词条匹配条件。
        """
        pos_ids = [s for s, _ in stats_pos]
        neg_ids = [s for s, _ in stats_neg]
        if not pos_ids:
            return None
        match = {"pos": pos_ids, "neg": neg_ids, "relaxed": False, "match_mode": "exact_stat_set"}

        async def query() -> dict:
            from .market import riven_market_weapon

            name = weapon.get("zh") or weapon.get("en") or weapon.get("url_name") or ""
            mw = await riven_market_weapon(self.client, name, weapon)
            rtype = mw.get("riven_type", "")
            # AND条件与顺序无关，规范化顺序使同组词条复用缓存。
            pos = sorted(set(self.client.normalize_riven_stats(pos_ids, rtype)))
            neg = sorted(set(self.client.normalize_riven_stats(neg_ids, rtype)))
            if len(pos) != len(pos_ids) or len(neg) != len(neg_ids):
                raise WarframeAPIError("词条无法完整转换为市场查询条件")
            auctions = await self.client.wm_riven_auctions(
                mw["url_name"],
                platform,
                positives=pos,
                negatives=neg,
                sorts=("price_asc",),
                retries=0,
                allow_attribute_fallback=False,
                timeout=RIVEN_ANALYSIS_PRICE_REQUEST_TIMEOUT_S,
            )
            pool = []
            pos_set, neg_set = set(pos), set(neg)
            for auction in auctions:
                if not isinstance(auction, dict) or not isinstance(auction.get("item"), dict):
                    continue
                attrs = auction["item"].get("attributes")
                if not isinstance(attrs, list) or len(attrs) != len(pos) + len(neg):
                    continue
                if any(
                    not isinstance(at, dict)
                    or not isinstance(at.get("url_name"), str)
                    or type(at.get("positive")) is not bool
                    for at in attrs
                ):
                    continue
                has_p = {at["url_name"] for at in attrs if at["positive"] is True}
                has_n = {at["url_name"] for at in attrs if at["positive"] is False}
                # 集合相等并核对总条数，排除多词条、重复词条和错误极性。
                if has_p == pos_set and has_n == neg_set:
                    pool.append(auction)
            summary = self.client.riven_buyout_summary(pool)
            summary.update(match)
            return summary

        try:
            return await asyncio.wait_for(query(), timeout=RIVEN_ANALYSIS_PRICE_BUDGET_S)
        except (WarframeAPIError, TimeoutError) as exc:
            logger.warning("紫卡分析同词条挂单暂不可用：%s", type(exc).__name__)
            return {"error": type(exc).__name__, **match}
        except Exception as exc:  # 附加信息异常不打挂分析；日志只保留错误类别。
            logger.error("紫卡分析同词条挂单内部异常：%s", type(exc).__name__)
            return {"error": type(exc).__name__, **match}
