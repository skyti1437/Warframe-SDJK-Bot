"""共用格式化入口。各类回复在 formatting 中构造，不依赖卡片皮肤。"""

from __future__ import annotations

from datetime import datetime

from . import display_time, i18n as i18n
from .card_document import MAX_BODY_LINES as MAX_BODY_LINES, CardPage as CardPage
from .market_contacts import ListingContact as ListingContact
from .display_time import format_time as format_time, parse_iso as parse_iso
from .display_values import (
    format_countdown as format_countdown,
    format_currency as format_currency,
    relic_asset_name as relic_asset_name,
    tier_cn as tier_cn,
)
from .formatting.alerts import (
    _nw_desc as _nw_desc,
    _source_language_line as _source_language_line,
    alert_reward_labels as alert_reward_labels,
    fmt_alerts as fmt_alerts,
    fmt_invasions as fmt_invasions,
    fmt_news as fmt_news,
    fmt_nightwave as fmt_nightwave,
)
from .formatting.auctions import (
    _riven_rolls as _riven_rolls,
    fmt_wr_auctions as fmt_wr_auctions,
    wr_sorted_auctions as wr_sorted_auctions,
)
from .formatting.bounties import (
    _OVERVIEW_N as _OVERVIEW_N,
    _bounty_entry_line as _bounty_entry_line,
    _one_word as _one_word,
    _oracle_region_block as _oracle_region_block,
    _oracle_summary as _oracle_summary,
    _oracle_task_lines as _oracle_task_lines,
    _region_rot_map as _region_rot_map,
    _rot_lines as _rot_lines,
    fmt_bounties as fmt_bounties,
    fornax_hub_label as fornax_hub_label,
)
from .formatting.bounty_names import (
    SYNDICATE_BOUNTY as SYNDICATE_BOUNTY,
    _bl as _bl,
    _synd_title as _synd_title,
    _vault_tier_name as _vault_tier_name,
)
from .formatting.bounty_nodes import (
    _BOUNTY_ENC_EN as _BOUNTY_ENC_EN,
    _BOUNTY_ENC_ZH as _BOUNTY_ENC_ZH,
    _BOUNTY_HEAD_PREFIX as _BOUNTY_HEAD_PREFIX,
    _BOUNTY_REGION_ORDER as _BOUNTY_REGION_ORDER,
    _bounty_type as _bounty_type,
    release_bounty_nodes as _release_bounty_nodes,
    _tier_of as _tier_of,
    _top_tiers as _top_tiers,
    de_zh as de_zh,
    oracle_bounty_facts as oracle_bounty_facts,
)
from .formatting.bounty_pool import (
    _BOUNTY_POOLS as _BOUNTY_POOLS,
    _POOL_FIXED_EN as _POOL_FIXED_EN,
    _bounty_reward_name as _bounty_reward_name,
    _build_pool_en_rev as _build_pool_en_rev,
    _disp_items as _disp_items,
    _fmt_high_value as _fmt_high_value,
    _fmt_pool_items as _fmt_pool_items,
    _is_high_value as _is_high_value,
    _pool_at_rot as _pool_at_rot,
    _pool_name_en as _pool_name_en,
    _pool_token_en as _pool_token_en,
    _region_tier_keys as _region_tier_keys,
    release_bounty_pool as _release_bounty_pool,
    _render_pool_rewards as _render_pool_rewards,
    _resolve_bounty_pool as _resolve_bounty_pool,
)
from .formatting.calendar import (
    SEASON_CN as SEASON_CN,
    _CAL_REWARD_CN as _CAL_REWARD_CN,
    _cal_name as _cal_name,
    calendar_season_name as calendar_season_name,
    fmt_calendar as fmt_calendar,
)
from .formatting.common import (
    RIVEN_GROUP_CN as RIVEN_GROUP_CN,
    RIVEN_TYPE_CN as RIVEN_TYPE_CN,
    _RAILJACK_TYPE_CN as _RAILJACK_TYPE_CN,
    _RARITY_EN as _RARITY_EN,
    _in_en as _in_en,
    _left as _left,
    _left_en as _left_en,
    _left_pair as _left_pair,
    _rarity_display as _rarity_display,
    countdown as countdown,
    fissure_mission_name as fissure_mission_name,
    fmt_platform_footer as fmt_platform_footer,
    mission_cn as mission_cn,
    page_window as page_window,
    riven_type_cn as riven_type_cn,
)
from .formatting.cycles import (
    EARTH_PLANTS as EARTH_PLANTS,
    ZARIMAN_CN as ZARIMAN_CN,
    _TC_TIMER_SECTIONS as _TC_TIMER_SECTIONS,
    _TIMER_DESC as _TIMER_DESC,
    _TIMER_SECTIONS as _TIMER_SECTIONS,
    _TIMER_SECTIONS_EN as _TIMER_SECTIONS_EN,
    _cycle_display_state as _cycle_display_state,
    cycle_location as cycle_location,
    cycle_state as cycle_state,
    fmt_cetus as fmt_cetus,
    fmt_timers as fmt_timers,
)
from .formatting.daily import (
    fmt_construction as fmt_construction,
    fmt_synth_targets as fmt_synth_targets,
)
from .formatting.digest import fmt_morning_digest as fmt_morning_digest
from .formatting.ducats import _DUCAT_TIER as _DUCAT_TIER, fmt_ducat_junk as fmt_ducat_junk
from .formatting.endgame import (
    _DESCENT_GOAL_ZH as _DESCENT_GOAL_ZH,
    _DESCENT_TYPE_KEEP_CN as _DESCENT_TYPE_KEEP_CN,
    _DESCENT_ZH as _DESCENT_ZH,
    _PROTOFRAME_FLOOR as _PROTOFRAME_FLOOR,
    _pretty_code as _pretty_code,
    _steel_level as _steel_level,
    descent_goal_label as descent_goal_label,
    descent_type_label as descent_type_label,
    fmt_archimedea as fmt_archimedea,
    fmt_descendia as fmt_descendia,
    fmt_incursions as fmt_incursions,
)
from .formatting.events import (
    PVP_STANDING_NOTE as PVP_STANDING_NOTE,
    fmt_clan_rewards as fmt_clan_rewards,
    fmt_conclave as fmt_conclave,
    fmt_events as fmt_events,
    fmt_flash_sales as fmt_flash_sales,
    fmt_void_storms as fmt_void_storms,
)
from .formatting.fissures import _fissure_faction as _fissure_faction, fmt_fissures as fmt_fissures
from .formatting.items import (
    _item_name as _item_name,
    official_item_display as official_item_display,
)
from .formatting.lich import (
    LICH_ELEM_ALT as LICH_ELEM_ALT,
    LICH_ELEM_CN as LICH_ELEM_CN,
    LICH_ELEM_EN as LICH_ELEM_EN,
    fmt_lich_cells as fmt_lich_cells,
    fmt_lich_row as fmt_lich_row,
    fmt_lich_table as fmt_lich_table,
    lich_element_name as lich_element_name,
)
from .formatting.market import (
    WM_WHISPER_BUY as WM_WHISPER_BUY,
    WM_WHISPER_SELL as WM_WHISPER_SELL,
    _ONLINE_RANK as _ONLINE_RANK,
    active_auctions as active_auctions,
    build_whisper as build_whisper,
    dps_removal_columns as dps_removal_columns,
    dps_removal_label as dps_removal_label,
    fmt_wm_orders as fmt_wm_orders,
    fmt_wm_set_parts as fmt_wm_set_parts,
    limit_notes as limit_notes,
    market_auctions as market_auctions,
    market_int as market_int,
    wm_best_price as wm_best_price,
)
from .formatting.merchants import (
    fmt_acrichis as fmt_acrichis,
    fmt_acrichis_week as fmt_acrichis_week,
    fmt_natahgasa_pending as fmt_natahgasa_pending,
    fmt_natahgasa_week as fmt_natahgasa_week,
    natahgasa_item_name as natahgasa_item_name,
)
from .formatting.parts import (
    _PIECE_MAX_ROWS as _PIECE_MAX_ROWS,
    fmt_relic_piece as fmt_relic_piece,
    fmt_relic_rewards as fmt_relic_rewards,
)
from .formatting.prime import (
    ducat_span as ducat_span,
    ducats_of as ducats_of,
    fmt_prime_vault as fmt_prime_vault,
    fmt_prime_vault_list as fmt_prime_vault_list,
    relic_reward_name as relic_reward_name,
)
from .formatting.ranks import (
    RANK_MIN_VOL48 as RANK_MIN_VOL48,
    RANK_MIN_VOL_NOTE as RANK_MIN_VOL_NOTE,
    _RANK_CAT_EN as _RANK_CAT_EN,
    _chart_line as _chart_line,
    _short_t as _short_t,
    fmt_rank_overview as fmt_rank_overview,
    fmt_rank_table as fmt_rank_table,
)
from .formatting.relic_plan import fmt_farm_plan as fmt_farm_plan
from .formatting.relics import (
    _HINT_MAX_CELLS as _HINT_MAX_CELLS,
    _RELIC_TIER_ORDER as _RELIC_TIER_ORDER,
    _TIER_PER_LINE as _TIER_PER_LINE,
    _fit_hints as _fit_hints,
    _hint_cells as _hint_cells,
    _relic_sort_key as _relic_sort_key,
    _tier_key as _tier_key,
    fmt_prime_relics as fmt_prime_relics,
    fmt_relic_by_tier as fmt_relic_by_tier,
    relic_cn as relic_cn,
    relic_en_key as relic_en_key,
)
from .formatting.riven_ranges import (
    _RIVEN_COMBO_ZH as _RIVEN_COMBO_ZH,
    _disp_dots as _disp_dots,
    fmt_riven_analysis as fmt_riven_analysis,
    fmt_riven_ranges as fmt_riven_ranges,
)
from .formatting.riven_stats import (
    _RIVEN_STAT_TC_KEYS as _RIVEN_STAT_TC_KEYS,
    _is_melee_weapon as _is_melee_weapon,
    _range_txt as _range_txt,
    _riven_range_text as _riven_range_text,
    _riven_stat_cn as _riven_stat_cn,
    _riven_stat_en as _riven_stat_en,
    _stat_name as _stat_name,
    _tc_riven_stat_name as _tc_riven_stat_name,
)
from .formatting.riven_weekly import (
    _VEILED_TYPE_ZH as _VEILED_TYPE_ZH,
    _riven_delta as _riven_delta,
    _riven_now_note as _riven_now_note,
    _veiled_name as _veiled_name,
    fmt_riven_type as fmt_riven_type,
    fmt_riven_weekly as fmt_riven_weekly,
    fmt_wm_veiled_summary as fmt_wm_veiled_summary,
)
from .formatting.sorties import (
    _ARCHON_SHARD as _ARCHON_SHARD,
    _REWARD_NAME_CN as _REWARD_NAME_CN,
    release_sorties as _release_sorties,
    fmt_archon as fmt_archon,
    fmt_sortie as fmt_sortie,
    sortie_rewards as sortie_rewards,
)
from .formatting.splice import (
    SPLICE_FIRST_ROWS as SPLICE_FIRST_ROWS,
    _SPLICE_FULL_ZH as _SPLICE_FULL_ZH,
    _game_stat_text as _game_stat_text,
    _splice_damage_name as _splice_damage_name,
    _splice_full as _splice_full,
    _splice_rows as _splice_rows,
    fmt_riven_splice as fmt_riven_splice,
    fmt_riven_splice_more as fmt_riven_splice_more,
    riven_splicer_name as riven_splicer_name,
    splice_class_name as splice_class_name,
    tc_riven_stat_aliases as tc_riven_stat_aliases,
    tc_splice_class as tc_splice_class,
)
from .formatting.steel import (
    release_steel as _release_steel,
    _shop_name as _shop_name,
    _steel_rotation as _steel_rotation,
    fmt_sliver_shop as fmt_sliver_shop,
    fmt_steel_essence_shop as fmt_steel_essence_shop,
    fmt_steel_path as fmt_steel_path,
    palladino_shop as palladino_shop,
    rotation_window as rotation_window,
    steel_rotation_index as steel_rotation_index,
    steel_shop as steel_shop,
    utc_today as utc_today,
    weekly_reset_info as weekly_reset_info,
)
from .formatting.trends import (
    fmt_trend as fmt_trend,
    normalize_trend_stats as normalize_trend_stats,
)
from .formatting.vendors import (
    _baro_cash as _baro_cash,
    _baro_group as _baro_group,
    fmt_baro_predict as fmt_baro_predict,
    fmt_daily_deals as fmt_daily_deals,
    fmt_void_trader as fmt_void_trader,
)
from .logging_compat import logger as logger
from .parser import (
    MISSION_CN as MISSION_CN,
    PLATFORM_DISPLAY as PLATFORM_DISPLAY,
    TIER_CN as TIER_CN,
)
from .sources.bounties import ORACLE_REGIONS as ORACLE_REGIONS, bounty_expiry as bounty_expiry
from .worldstate.tiers import ERA_ORDER

_TIER_ORDER = ERA_ORDER


def _now() -> datetime:
    return display_time.utc_now()


def _release_cached_data():
    """由持有模块分别清理缓存，避免重新赋值后仍保留旧引用。"""
    _release_bounty_nodes()
    _release_sorties()
    _release_steel()
    _release_bounty_pool()
