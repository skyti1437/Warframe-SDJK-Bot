"""设置项、可选平台和输入校验。"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from .operations import PLUGIN_ROOT, _panel_error
from .runtime import (
    price_card_url,
    AssetPackError,
    damage_engine,
    normalize_community_base,
    normalize_mirror_base,
    parse_de_worldstate_urls,
    riven_sale,
    validate_numeric_setting,
)


# ---------------------------------------------------------------------------
# 设置（读 _conf_schema.json；写回 AstrBot 的插件配置对象）
# ---------------------------------------------------------------------------
SCHEMA_PATH = PLUGIN_ROOT / "_conf_schema.json"

# 分组只是展示用；schema 里新增的键没列进来会落到「其他」，不会丢
SETTINGS_GROUPS = [
    (
        "数据源",
        [
            "worldsource",
            "de_worldstate_url",
            "de_prefer_ipv6",
            "proxy",
            "http_timeout",
            "flaresolverr_enabled",
            "flaresolverr_urls",
            "community_data_url",
            "asset_auto_download",
            "asset_mirror_base_url",
            "wfhelper_valence",
            "builtin_proxy_dns",
            "riven_market_enabled",
        ],
    ),
    (
        "输出",
        [
            "render_mode",
            "page_size",
            "default_language",
            "display_timezone",
            "default_platform",
            "wiki_intro",
            "wiki_link_source",
        ],
    ),
    (
        "QQ",
        [
            "qq_markdown_cards",
            "qq_merge_image_actions",
            "qq_price_detail_url",
            "qq_price_cover_url",
        ],
    ),
    ("Telegram / Discord / Slack / KOOK", ["text_chunk_limit"]),
    ("推送", ["push_interval", "digest_timezone"]),
    # 视觉模型按读图角色分组；装备文字渠道留空时继承识卡主读。
    ("视觉模型 · 兼容主渠道", ["vision_provider_id"]),
    (
        "视觉模型 · 紫卡识别",
        ["vision_provider_id_riven", "vision_provider_id_line", "vision_provider_id_line_recheck"],
    ),
    (
        "视觉模型 · 配卡识别（识卡）",
        ["vision_provider_id_scan", "vision_provider_id_scan_equipment"],
    ),
    # 冷却与并发对紫卡截图和配卡截图都生效；详情模式只管识卡
    ("识图行为", ["scan_cooldown", "scan_max_concurrent", "scan_detail_mode"]),
    (
        "伤害引擎",
        [
            "damage_engine_mode",
            "damage_engine_url",
            "damage_engine_network_policy",
            "damage_engine_portable_port",
            "damage_engine_portable_bundle_sha256",
            "damage_engine_token",
        ],
    ),
    ("紫卡出售参考", ["riven_sale_sheet_url"]),
    ("权限", ["super_admins"]),
]

# 只对部分聊天平台起作用的设置：设置页按「当前在用的平台」显示，其余默认收起（值照常保存与生效）
PLATFORM_LABELS = {
    "aiocqhttp": "QQ（OneBot / NapCat）",
    "qq_official": "QQ 官方机器人",
    "qq_official_webhook": "QQ 官方机器人（Webhook）",
    "telegram": "Telegram",
    "discord": "Discord",
    "slack": "Slack",
    "kook": "KOOK",
}

FIELD_PLATFORMS = {
    "qq_markdown_cards": ["qq_official"],
    "qq_merge_image_actions": ["qq_official"],
    "qq_price_detail_url": ["qq_official"],
    "qq_price_cover_url": ["qq_official"],
    "text_chunk_limit": ["telegram", "discord", "slack", "kook"],
}

# 面板内部流程管理的键，不作为普通设置项列出。
PANEL_LANGUAGE = "panel_language"

PANEL_LANGUAGE_INITIALIZED = "panel_language_initialized"

PANEL_ONLY_KEYS = frozenset(
    {
        "panel_platforms",
        "vision_routes_isolated",
        "disabled_commands",
        PANEL_LANGUAGE,
        PANEL_LANGUAGE_INITIALIZED,
    }
)

# 改了要重载插件才生效的键（在 __init__ 里构造进 WarframeClient / GroupStore 的）；其余运行时直接读 cfg，保存即生效
RELOAD_KEYS = frozenset(
    {
        "worldsource",
        "de_worldstate_url",
        "http_timeout",
        "proxy",
        "flaresolverr_enabled",
        "flaresolverr_urls",
        "default_platform",
    }
)

ENGINE_FIELD_MESSAGES = {
    "damage_engine_url": "engine.settings.remote_url",
    "damage_engine_portable_port": "engine.settings.local_port",
    "damage_engine_token": "engine.settings.remote_token",
    "scan_detail_mode": "engine.settings.scan_detail_mode",
}


def _field_message_keys(key: str) -> dict[str, str]:
    prefix = ENGINE_FIELD_MESSAGES.get(key, f"field.{key}")
    return {"label_key": f"{prefix}.label", "hint_key": f"{prefix}.hint"}


class _FieldError(ValueError):
    def __init__(self, code: str, message: str, **params):
        super().__init__(message)
        self.code = f"field.{code}"
        self.params = params


def _settings_errors(errors: dict[str, _FieldError]) -> dict:
    return _panel_error(
        "settings.invalid",
        "；".join(f"{key}：{error}" for key, error in errors.items()),
        errors=[
            {"field": key, "code": error.code, "params": error.params, "message": str(error)}
            for key, error in errors.items()
        ],
    )


def coerce_setting(spec: dict, value: Any, *, key: str = "") -> Any:
    """按 schema 类型校验 / 转换一个值；不合法抛 ValueError（带中文原因）。"""
    t = spec.get("type", "string")
    if t == "bool":
        if isinstance(value, bool):
            return value
        raise _FieldError("invalid_boolean", "应为开 / 关")
    if t == "int":
        if isinstance(value, bool):
            raise _FieldError("expected_integer", "应为整数")
        try:
            v = int(str(value).strip())
        except ValueError:
            raise _FieldError("expected_integer", "应为整数") from None
        if v < 0:
            raise _FieldError("negative", "不能为负数")
        validate_numeric_setting(key, v)
        return v
    if t == "float":
        try:
            v = float(str(value).strip())
        except ValueError:
            raise _FieldError("expected_number", "应为数字") from None
        validate_numeric_setting(key, v)
        return v
    if t == "list":
        limit = 64 * 1024
        if isinstance(value, (str, list)) and len(value) > limit:
            raise _FieldError("too_long", "列表太长", limit=limit)
        if isinstance(value, str):
            value = [x for x in re.split(r"[,，\s]+", value) if x]
        if not isinstance(value, list):
            raise _FieldError("expected_list", "应为列表")
        values = []
        length = max(0, len(value) - 1)
        for item in value:
            if not isinstance(item, str) and not (key == "super_admins" and type(item) is int):
                raise _FieldError("expected_list", "列表元素格式无效")
            raw = str(item)
            length += len(raw)
            if length > limit:
                raise _FieldError("too_long", "列表太长", limit=limit)
            if text := raw.strip():
                values.append(text)
        return values
    if key == "de_worldstate_url":
        # 面板复用逐行输入控件，宿主配置仍存字符串，兼容原来的单地址配置。
        if isinstance(value, list) and all(isinstance(item, str) for item in value):
            value = "\n".join(value)
        if not isinstance(value, str) or len(value) > 2000:
            raise _FieldError("de_url_list", "请输入由逗号或换行分隔的 HTTP(S) 地址", limit=2000)
        urls = parse_de_worldstate_urls(value)
        for url in urls:
            try:
                parts = urlsplit(url)
                if (
                    parts.scheme not in ("http", "https")
                    or not parts.hostname
                    or parts.port == 0
                    or parts.username is not None
                    or any(c.isspace() for c in url)
                ):
                    raise ValueError
            except ValueError:
                raise _FieldError(
                    "de_url", "每个 DE 地址必须是合法的 HTTP(S) 地址，且不带账号密码"
                ) from None
        return ", ".join(urls)
    if key == "community_data_url":
        if value == "":
            return ""
        if (
            isinstance(value, str)
            and len(value) <= 2000
            and (base := normalize_community_base(value))
        ):
            return base
        raise _FieldError(
            "community_url", "请输入有效的 HTTP(S) 社区数据地址，且不带凭据、查询串或片段"
        )
    if key == "asset_mirror_base_url":
        try:
            return normalize_mirror_base(value)
        except AssetPackError:
            raise _FieldError(
                "mirror_url", "请输入不带凭据、查询串或片段的 HTTPS 镜像前缀"
            ) from None
    if not isinstance(value, str):
        raise _FieldError("expected_text", "请输入文本")
    v = "simulation" if key == "damage_engine_mode" and value == "builtin" else value
    opts = spec.get("options")
    if opts and v not in opts:
        raise _FieldError("invalid_choice", f"只能是 {' / '.join(map(str, opts))}", choices=opts)
    if len(v) > 2000:
        raise _FieldError("too_long", "太长", limit=2000)
    if key in {"qq_price_detail_url", "qq_price_cover_url"} and v:
        if not price_card_url(v, "item"):
            raise _FieldError("price_card_url", "请填写有效的公网 HTTPS 地址，物品标识仅可用于路径")
    if key == "proxy" and v:
        import httpx

        try:
            parts = urlsplit(v)
            if (
                parts.scheme not in {"http", "https", "socks5", "socks5h"}
                or not parts.hostname
                or parts.port == 0
                or parts.path not in ("", "/")
                or any(c.isspace() or ord(c) < 32 or c in "\\?#\x7f" for c in v)
            ):
                raise ValueError
            httpx.Proxy(v)
        except (ValueError, httpx.InvalidURL):
            raise _FieldError("proxy_url", "请输入有效的 HTTP(S) 或 SOCKS5 代理地址") from None
    if key == "damage_engine_url":
        try:
            return damage_engine.engine_url(v or damage_engine.DEFAULT_URL)
        except ValueError as exc:
            raise _FieldError("engine_url", str(exc)) from None
    if key == "riven_sale_sheet_url":
        try:
            return riven_sale.source_url(v)
        except ValueError as exc:
            raise _FieldError("sale_url", str(exc)) from None
    if key == "damage_engine_token" and (
        not v.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in v)
    ):
        raise _FieldError("token_ascii", "令牌只接受可见 ASCII 字符")
    return v
