"""只在此处选择插件包或独立脚本的核心模块，包内导入失败须原样抛出。"""

from __future__ import annotations

if __package__ == "host.panel":
    from core import (
        __version__ as PLUGIN_VERSION,
        damage_engine,
        data_registry,
        display_time,
        i18n,
        paths,
        riven_sale,
        source_status,
    )
    from core.api_client import (
        COMMUNITY_FILES,
        COMMUNITY_RESULTS,
        RIVEN_RT_MANUAL_COOLDOWN,
        WarframeAPIError,
        font_url_transport,
        normalize_community_base,
        parse_de_worldstate_urls,
        private_url_reason,
        public_error_text,
        refresh_receipt,
    )
    from core.asset_packs import BLOCK as ASSET_BLOCK, AssetPackError, normalize_mirror_base
    from core.card_fonts import locale_fonts
    from core.command_catalog import (
        COMMAND_CATALOG,
        COMMAND_DESCRIPTIONS,
        DEFAULT_DISABLED_COMMANDS,
        ENGINE_REQUIRED_COMMANDS,
        GLOBAL_PROTECTED_COMMANDS,
        _COMMAND_GROUPS,
        _Command,
        _disabled_command_keys,
        _global_disabled_commands,
        load_schema,
    )
    from core.commands.base import validate_numeric_setting
    from core.commands.dun import _EV_EN
    from core.commands.riven import riven_read_selection
    from core.commands.vision import _prov_id, original_vision_prompt
    from core.game_terms import term
    from core.i18n import _unique_object
    from core.local_ocr import OCRConflict, decode_image_data_url
    from core.qq_price_card import price_card_url
    from core.logging_compat import (
        logger,
        mask_id,
        mask_umo,
        redact_httpcore_trace,
        suppress_httpx_request_log,
    )
    from core.parser import COMMAND_ALIASES, COMMAND_ALIASES_EN
    from core.profile import PROFILE
    from core.push import push_restriction
    from core.store import push_pause_reason
    from core.ui_messages import _MESSAGES, push_notice, ui
    from core.vision_compare import prepare_image, run_comparison
    from core.vision_prompt_presets import preset_catalog, preset_detail
    from core.vision_prompts import MAX_PROMPT_LENGTH, PromptConflict, TASKS
else:
    from ...core import (
        __version__ as PLUGIN_VERSION,
        damage_engine,
        data_registry,
        display_time,
        i18n,
        paths,
        riven_sale,
        source_status,
    )
    from ...core.api_client import (
        COMMUNITY_FILES,
        COMMUNITY_RESULTS,
        RIVEN_RT_MANUAL_COOLDOWN,
        WarframeAPIError,
        font_url_transport,
        normalize_community_base,
        parse_de_worldstate_urls,
        private_url_reason,
        public_error_text,
        refresh_receipt,
    )
    from ...core.asset_packs import BLOCK as ASSET_BLOCK, AssetPackError, normalize_mirror_base
    from ...core.card_fonts import locale_fonts
    from ...core.command_catalog import (
        COMMAND_CATALOG,
        COMMAND_DESCRIPTIONS,
        DEFAULT_DISABLED_COMMANDS,
        ENGINE_REQUIRED_COMMANDS,
        GLOBAL_PROTECTED_COMMANDS,
        _COMMAND_GROUPS,
        _Command,
        _disabled_command_keys,
        _global_disabled_commands,
        load_schema,
    )
    from ...core.commands.base import validate_numeric_setting
    from ...core.commands.dun import _EV_EN
    from ...core.commands.riven import riven_read_selection
    from ...core.commands.vision import _prov_id, original_vision_prompt
    from ...core.game_terms import term
    from ...core.i18n import _unique_object
    from ...core.local_ocr import OCRConflict, decode_image_data_url
    from ...core.qq_price_card import price_card_url
    from ...core.logging_compat import (
        logger,
        mask_id,
        mask_umo,
        redact_httpcore_trace,
        suppress_httpx_request_log,
    )
    from ...core.parser import COMMAND_ALIASES, COMMAND_ALIASES_EN
    from ...core.profile import PROFILE
    from ...core.push import push_restriction
    from ...core.store import push_pause_reason
    from ...core.ui_messages import _MESSAGES, push_notice, ui
    from ...core.vision_compare import prepare_image, run_comparison
    from ...core.vision_prompt_presets import preset_catalog, preset_detail
    from ...core.vision_prompts import MAX_PROMPT_LENGTH, PromptConflict, TASKS

__all__ = (
    "ASSET_BLOCK",
    "AssetPackError",
    "COMMAND_ALIASES",
    "COMMAND_ALIASES_EN",
    "COMMAND_CATALOG",
    "COMMAND_DESCRIPTIONS",
    "COMMUNITY_FILES",
    "COMMUNITY_RESULTS",
    "DEFAULT_DISABLED_COMMANDS",
    "ENGINE_REQUIRED_COMMANDS",
    "GLOBAL_PROTECTED_COMMANDS",
    "MAX_PROMPT_LENGTH",
    "OCRConflict",
    "PLUGIN_VERSION",
    "PROFILE",
    "PromptConflict",
    "RIVEN_RT_MANUAL_COOLDOWN",
    "TASKS",
    "WarframeAPIError",
    "_COMMAND_GROUPS",
    "_Command",
    "_EV_EN",
    "_MESSAGES",
    "_disabled_command_keys",
    "_global_disabled_commands",
    "_prov_id",
    "_unique_object",
    "damage_engine",
    "data_registry",
    "decode_image_data_url",
    "display_time",
    "font_url_transport",
    "i18n",
    "load_schema",
    "locale_fonts",
    "logger",
    "mask_id",
    "mask_umo",
    "normalize_community_base",
    "normalize_mirror_base",
    "original_vision_prompt",
    "parse_de_worldstate_urls",
    "paths",
    "prepare_image",
    "preset_catalog",
    "preset_detail",
    "price_card_url",
    "private_url_reason",
    "public_error_text",
    "push_notice",
    "push_pause_reason",
    "push_restriction",
    "redact_httpcore_trace",
    "refresh_receipt",
    "riven_read_selection",
    "riven_sale",
    "run_comparison",
    "source_status",
    "suppress_httpx_request_log",
    "term",
    "ui",
    "validate_numeric_setting",
)
