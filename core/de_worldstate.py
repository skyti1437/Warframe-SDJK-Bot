"""DE 与社区世界状态的共用入口。表、解析器和故障隔离按数据域置于 worldstate。"""

from __future__ import annotations

import time as time
from datetime import datetime as datetime, timezone as timezone

from . import drops as drops, i18n as i18n
from .ui_messages import ui as ui
from .worldstate.alerts import (
    _alert_title as _alert_title,
    _parse_alerts as _parse_alerts,
    _parse_invasions as _parse_invasions,
    tc_alert_rewards as tc_alert_rewards,
)
from .worldstate.bounties import (
    SOLARIS_SUPPLEMENT_JOBS as SOLARIS_SUPPLEMENT_JOBS,
    _job_meta as _job_meta,
    _parse_syndicate_missions as _parse_syndicate_missions,
    _syndicate_display as _syndicate_display,
    adapt_community_syndicate_missions as adapt_community_syndicate_missions,
)
from .worldstate.bundle import (
    next_update_ms as next_update_ms,
    parse_worldstate as parse_worldstate,
)
from .worldstate.calendar import (
    CAL_UPGRADE_CN as CAL_UPGRADE_CN,
    _cal_desc_clean as _cal_desc_clean,
    _calendar_reward_name as _calendar_reward_name,
    _calendar_upgrade_zh as _calendar_upgrade_zh,
    _parse_calendar as _parse_calendar,
    community_calendar as community_calendar,
)
from .worldstate.community import (
    community_alerts as community_alerts,
    community_archimedeas as community_archimedeas,
    community_clan_rewards as community_clan_rewards,
    community_conclave as community_conclave,
    community_cycle as community_cycle,
    community_daily_deals as community_daily_deals,
    community_descendia as community_descendia,
    community_flash_sales as community_flash_sales,
    community_goals as community_goals,
    community_invasions as community_invasions,
    community_prime_vault as community_prime_vault,
)
from .worldstate.conquests import (
    DESCENT_TYPES as DESCENT_TYPES,
    _conquest_text as _conquest_text,
    _parse_archimedea as _parse_archimedea,
)
from .worldstate.cycles import (
    CETUS_NIGHT_MS as CETUS_NIGHT_MS,
    CETUS_PERIOD_S as CETUS_PERIOD_S,
    DUVIRI_STATES as DUVIRI_STATES,
    DUVIRI_STATES_CN as DUVIRI_STATES_CN,
    cetus_cycle as cetus_cycle,
    duviri_cycle as duviri_cycle,
    duviri_mood_cn as duviri_mood_cn,
    earth_cycle as earth_cycle,
    vallis_cycle as vallis_cycle,
    zariman_cycle as zariman_cycle,
)
from .worldstate.descendia import (
    DESCENT_GOAL_CAVEAT as DESCENT_GOAL_CAVEAT,
    DESCENT_GOAL_NO_KEY as DESCENT_GOAL_NO_KEY,
    DESCENT_TYPE_NO_KEY as DESCENT_TYPE_NO_KEY,
    _COH_NS as _COH_NS,
    _parse_descendia as _parse_descendia,
    descent_goal_official as descent_goal_official,
    descent_goal_zh as descent_goal_zh,
    descent_type_official as descent_type_official,
    descent_type_zh as descent_type_zh,
)
from .worldstate.events import (
    PVP_MODE_CN as PVP_MODE_CN,
    PVP_MODE_EN as PVP_MODE_EN,
    _parse_conclave as _parse_conclave,
    _parse_goals as _parse_goals,
    _parse_void_storms as _parse_void_storms,
    conclave_text as conclave_text,
    pvp_mode_name as pvp_mode_name,
)
from .worldstate.factions import faction_name as faction_name
from .worldstate.items import (
    MANUAL_ITEM_NAMES as MANUAL_ITEM_NAMES,
    MANUAL_ITEM_NAMES_EN as MANUAL_ITEM_NAMES_EN,
    _CJK_RE as _CJK_RE,
    _credits_asset as _credits_asset,
    credits_text as credits_text,
    item_name as item_name,
    item_name_opt as item_name_opt,
    item_name_opt_ex as item_name_opt_ex,
    official_item_zh as official_item_zh,
    warframe_blueprint as warframe_blueprint,
)
from .worldstate.language import (
    _card_lang_by_tail as _card_lang_by_tail,
    _challenge_table as _challenge_table,
    _is_placeholder as _is_placeholder,
    challenge_zh as challenge_zh,
    language_text as language_text,
    language_text_zh as language_text_zh,
    text_cn as text_cn,
)
from .worldstate.missions import (
    _parse_fissures as _parse_fissures,
    fissure_mission as fissure_mission,
    fissure_tier as fissure_tier,
    level_text as level_text,
    mission_type as mission_type,
    mission_type_display as mission_type_display,
    mission_type_zh_by_name as mission_type_zh_by_name,
    node_level as node_level,
)
from .worldstate.news import (
    _PROJECT_KEYS as _PROJECT_KEYS,
    _construction_project_event as _construction_project_event,
    _construction_project_name as _construction_project_name,
    _parse_construction as _parse_construction,
    _parse_news as _parse_news,
    community_news as community_news,
)
from .worldstate.nightwave import (
    _event_identity as _event_identity,
    _parse_nightwave as _parse_nightwave,
    _script_parameters as _script_parameters,
    community_nightwave as community_nightwave,
    nightwave_text as nightwave_text,
)
from .worldstate.nodes import (
    PLANET_CN as PLANET_CN,
    _NODE_KEY_RE as _NODE_KEY_RE,
    _REGION_LANGUAGE_KEYS as _REGION_LANGUAGE_KEYS,
    _localized_node_parts as _localized_node_parts,
    _node_name as _node_name,
    _sol_node_index as _sol_node_index,
    legacy_node_field as legacy_node_field,
    node_display_keys as node_display_keys,
    node_key_of as node_key_of,
    nodes_zh as nodes_zh,
    planet_name as planet_name,
    release_node_index,
    sol_node as sol_node,
    source_node_key as source_node_key,
)
from .worldstate.sorties import (
    ARCHON_STAGE_LEVELS as ARCHON_STAGE_LEVELS,
    _parse_sortie as _parse_sortie,
    archon_code as archon_code,
    archon_name as archon_name,
    archon_stage_level as archon_stage_level,
    sortie_boss as sortie_boss,
    sortie_modifier as sortie_modifier,
)
from .worldstate.synthesis import _parse_synth as _parse_synth
from .worldstate.tables import (
    DATA_DIR as DATA_DIR,
    _load as _load,
    _load_file as _load_file,
    path_table_index as path_table_index,
)
from .worldstate.tiers import VOIDSTORM_TIER_CN as VOIDSTORM_TIER_CN
from .worldstate.times import (
    _fmt_left as _fmt_left,
    _in_window as _in_window,
    _iso as _iso,
    _iso_of as _iso_of,
    _ms as _ms,
)
from .worldstate.vendors import (
    _parse_clan_rewards as _parse_clan_rewards,
    _parse_daily_deals as _parse_daily_deals,
    _parse_flash_sales as _parse_flash_sales,
    _parse_prime_vault as _parse_prime_vault,
    _parse_void_trader as _parse_void_trader,
)


def _release_cached_data():
    release_node_index()
