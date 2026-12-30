"""面板统一注册、停用与并发状态。功能按域分布在 host.panel，兼容两种插件加载方式。"""

from __future__ import annotations

import asyncio
import threading
import time
from functools import wraps
from pathlib import Path
from typing import Any, Optional

from .panel.catalog import (
    _panel_template_fields as _panel_template_fields,
    panel_catalog as panel_catalog,
    panel_template_fields as panel_template_fields,
    validate_panel_messages as validate_panel_messages,
)
from .panel.commands import CommandRoutes
from .panel.comparison import ComparisonRoutes, _COMPARE_TTL as _COMPARE_TTL
from .panel.fonts import (
    FULL_FONTS as FULL_FONTS,
    FontRoutes,
    _FONT_REPAIR_UNSET as _FONT_REPAIR_UNSET,
    _FONT_SUFFIXES as _FONT_SUFFIXES,
    _IMPORT_MAX_BYTES as _IMPORT_MAX_BYTES,
    _IMPORT_MIN_BYTES as _IMPORT_MIN_BYTES,
    _MIN_FONT_BYTES as _MIN_FONT_BYTES,
    font_id as font_id,
    render_font_sample as render_font_sample,
    safe_font_name as safe_font_name,
)
from .panel.migration import MigrationRoutes, _MIGRATION_TTL as _MIGRATION_TTL
from .panel.ocr import OCRRoutes
from .panel.operations import (
    PLUGIN_ROOT as PLUGIN_ROOT,
    _PanelClosed,
    _PanelInputError,
    _panel_diagnostic,
    _panel_error,
    _write_config_changes as _write_config_changes,
    cancel_background_task,
)
from .panel.overview import (
    ABOUT_SOURCES as ABOUT_SOURCES,
    OverviewRoutes,
    PUBLIC_REPO as PUBLIC_REPO,
    _LOADED_AT as _LOADED_AT,
    _astrbot_version as _astrbot_version,
    _meta_of as _meta_of,
    about_info as about_info,
    ledger_rows as ledger_rows,
)
from .panel.preferences import (
    ENGINE_FIELD_MESSAGES as ENGINE_FIELD_MESSAGES,
    FIELD_PLATFORMS as FIELD_PLATFORMS,
    PANEL_LANGUAGE as PANEL_LANGUAGE,
    PANEL_LANGUAGE_INITIALIZED as PANEL_LANGUAGE_INITIALIZED,
    PANEL_ONLY_KEYS as PANEL_ONLY_KEYS,
    PLATFORM_LABELS as PLATFORM_LABELS,
    RELOAD_KEYS,
    SCHEMA_PATH as SCHEMA_PATH,
    SETTINGS_GROUPS as SETTINGS_GROUPS,
    _FieldError as _FieldError,
    _field_message_keys as _field_message_keys,
    _settings_errors as _settings_errors,
    coerce_setting as coerce_setting,
)
from .panel.resources import (
    REQUIREMENTS as REQUIREMENTS,
    ResourceRoutes,
    _satisfies as _satisfies,
    _ver_tuple as _ver_tuple,
    deps_status as deps_status,
)
from .panel.routes import ROUTES
from .panel.runtime import (
    ASSET_BLOCK as ASSET_BLOCK,
    AssetPackError,
    COMMAND_ALIASES as COMMAND_ALIASES,
    COMMAND_ALIASES_EN as COMMAND_ALIASES_EN,
    COMMAND_CATALOG as COMMAND_CATALOG,
    COMMAND_DESCRIPTIONS as COMMAND_DESCRIPTIONS,
    DEFAULT_DISABLED_COMMANDS as DEFAULT_DISABLED_COMMANDS,
    ENGINE_REQUIRED_COMMANDS as ENGINE_REQUIRED_COMMANDS,
    GLOBAL_PROTECTED_COMMANDS as GLOBAL_PROTECTED_COMMANDS,
    MAX_PROMPT_LENGTH as MAX_PROMPT_LENGTH,
    PROFILE,
    PromptConflict as PromptConflict,
    RIVEN_RT_MANUAL_COOLDOWN as RIVEN_RT_MANUAL_COOLDOWN,
    TASKS as TASKS,
    WarframeAPIError as WarframeAPIError,
    _COMMAND_GROUPS as _COMMAND_GROUPS,
    _Command as _Command,
    _EV_EN as _EV_EN,
    _disabled_command_keys as _disabled_command_keys,
    _global_disabled_commands as _global_disabled_commands,
    _prov_id as _prov_id,
    damage_engine,
    data_registry as data_registry,
    display_time as display_time,
    font_url_transport as font_url_transport,
    i18n as i18n,
    load_schema as load_schema,
    locale_fonts as locale_fonts,
    logger,
    mask_id as mask_id,
    mask_umo as mask_umo,
    normalize_community_base as normalize_community_base,
    normalize_mirror_base as normalize_mirror_base,
    original_vision_prompt as original_vision_prompt,
    parse_de_worldstate_urls as parse_de_worldstate_urls,
    paths as paths,
    prepare_image as prepare_image,
    preset_catalog as preset_catalog,
    preset_detail as preset_detail,
    private_url_reason as private_url_reason,
    public_error_text as public_error_text,
    push_pause_reason as push_pause_reason,
    redact_httpcore_trace as redact_httpcore_trace,
    refresh_receipt as refresh_receipt,
    riven_read_selection as riven_read_selection,
    riven_sale as riven_sale,
    run_comparison as run_comparison,
    source_status as source_status,
    suppress_httpx_request_log as suppress_httpx_request_log,
    term as term,
    ui as ui,
    validate_numeric_setting as validate_numeric_setting,
)
from .panel.settings import SettingsRoutes
from .panel.sources import SourceRoutes, _DATA_TEST_TTL as _DATA_TEST_TTL
from .panel.subscriptions import (
    SubscriptionRoutes,
    pause_info as pause_info,
    paused_session_count as paused_session_count,
    push_state as push_state,
    session_key as session_key,
    subscriptions as subscriptions,
)
from .panel.theme import (
    PREVIEW_EN as PREVIEW_EN,
    PREVIEW_FOOT as PREVIEW_FOOT,
    PREVIEW_LINES as PREVIEW_LINES,
    PREVIEW_TITLE as PREVIEW_TITLE,
    THEME_PRESETS as THEME_PRESETS,
    ThemeRoutes,
    _IMG_MAX_BYTES as _IMG_MAX_BYTES,
    _IMG_MAX_SIDE as _IMG_MAX_SIDE,
    _THEME_DRAFT_LIMIT as _THEME_DRAFT_LIMIT,
    _THEME_DRAFT_TTL as _THEME_DRAFT_TTL,
    _panel_sample as _panel_sample,
)
from .panel.uploads import UploadRoutes
from .panel.vision import (
    VisionRoutes,
    _LIVE_MAX_TRIES as _LIVE_MAX_TRIES,
    _PING_PNG as _PING_PNG,
    _RIVEN_SWITCH_ROUTES as _RIVEN_SWITCH_ROUTES,
    _VISION_CALL_AUDIT as _VISION_CALL_AUDIT,
    _VISION_ROUTES as _VISION_ROUTES,
    _VisionRouteProbe as _VisionRouteProbe,
    _png_data_url as _png_data_url,
)
from .panel_status import (
    ACRITHIS_WEEK_NAME as ACRITHIS_WEEK_NAME,
    FRESH_USED as FRESH_USED,
    INFO as INFO,
    NATAHGASA_WEEK_NAME as NATAHGASA_WEEK_NAME,
    OK as OK,
    RANKS_NAME as RANKS_NAME,
    RIVEN_RT_NAME as RIVEN_RT_NAME,
    RIVEN_WEEKLY_NAME as RIVEN_WEEKLY_NAME,
    STALE as STALE,
    WARN as WARN,
    WarframeClient as WarframeClient,
    _FRESH_ITEMS as _FRESH_ITEMS,
    _age_text as _age_text,
    _data_check_error as _data_check_error,
    _fresh_part as _fresh_part,
    _load as _load,
    _load_snapshot as _load_snapshot,
    _parse_iso as _parse_iso,
    _row as _row,
    baro as baro,
    community_acrithis_ok as community_acrithis_ok,
    community_natahgasa_ok as community_natahgasa_ok,
    datetime as datetime,
    freshness as freshness,
    registry_rows as registry_rows,
    timedelta as timedelta,
    timezone as timezone,
)


class WebPanel(
    OCRRoutes,
    OverviewRoutes,
    SourceRoutes,
    VisionRoutes,
    FontRoutes,
    ResourceRoutes,
    UploadRoutes,
    ComparisonRoutes,
    CommandRoutes,
    SettingsRoutes,
    MigrationRoutes,
    SubscriptionRoutes,
    ThemeRoutes,
):
    """把面板路由挂到 AstrBot（``context.register_web_api``）。"""

    # 界面扩展沿用同一套保存和校验，字段分组与重载标识由安装版本声明。
    extra_settings: dict[str, tuple[str, ...]] = {}
    reload_keys = RELOAD_KEYS

    def __init__(self, plugin, plugin_name: str):
        self.p = plugin
        self.name = plugin_name
        self.closed = False
        # 草稿、诊断和迁移都按同一个单调时钟过期，不受系统时间调整影响。
        self._monotonic = time.monotonic
        self._overview_scans: dict[Path, asyncio.Task] = {}
        self._operations: set[asyncio.Task] = set()
        self._cleanup: Optional[asyncio.Future] = None
        self._refresh_lock = asyncio.Lock()
        self._test_lock = asyncio.Lock()
        self._ocr_check_lock = asyncio.Lock()
        self._asset_imports: set[str] = set()
        self._data_test_cache: dict[str, tuple[float, tuple, dict]] = {}
        self._compare_preparing: dict[str, asyncio.Task | None] = {}
        self._compare_jobs: dict[str, dict] = {}
        self._compare_results: dict[str, dict] = {}
        self._compare_task: Optional[asyncio.Task] = None
        self._deps_lock = asyncio.Lock()
        self._save_lock = asyncio.Lock()
        self._command_history: dict[str, frozenset[str]] = {}
        self._legacy_command_form = None
        self._legacy_ambiguous_keys = set()
        self._migration_previews: dict[str, dict] = {}
        self._appearance_lock = threading.RLock()
        self._theme_drafts: dict[str, tuple[str, bytes, float]] = {}
        self._draft_lock = threading.Lock()
        self._theme_uploads = 0
        self._cache_timer: Optional[asyncio.TimerHandle] = None
        self._render_tasks: set[asyncio.Task] = set()
        self._font_task: Optional[asyncio.Task] = None
        self._font_info: dict = {}
        self._preview_r = None  # 预览专用渲染器（独立缓存目录，免得清理时误删正要发出的卡片）  # (路径, mtime, 大小) → 覆盖探测结果（ttc 逐面探测，缓存免得每次刷新重算）
        self.font_job: dict = {"state": "idle"}  # idle / running / done / failed
        self._http_factory = None  # 测试注入（httpx.MockTransport）；None = httpx.AsyncClient

    def routes(self) -> list[tuple[str, Any, list[str], str]]:
        return [
            (f"/{self.name}/{name}", getattr(self, name), [method], label)
            for name, method, label in ROUTES
        ]

    @staticmethod
    def _route_response(handler):
        @wraps(handler)
        async def respond():
            try:
                return await handler()
            except _PanelInputError as exc:
                return _panel_error("panel.invalid_request", str(exc))
            except Exception as exc:  # noqa: BLE001 - 单次面板请求失败不影响其他路由
                logger.warning("面板接口 %s 执行失败（%s）", handler.__name__, type(exc).__name__)
                return _panel_error(
                    "panel.request_failed",
                    "面板请求失败，请稍后重试",
                    params={"route": handler.__name__},
                    diagnostic=_panel_diagnostic(exc),
                )

        return respond

    def register(self, context, *, routes=None) -> bool:
        """注册路由；旧版 AstrBot 没有该能力或注册失败只记日志，不影响插件其余功能。"""
        reg = getattr(context, "register_web_api", None)
        if not callable(reg):
            logger.info("当前 AstrBot 不支持插件页面接口，运维面板不可用")
            return False
        try:
            for route, fn, methods, desc in self.routes() if routes is None else routes:
                reg(
                    route,
                    self._route_response(fn),
                    methods,
                    desc.replace("SDJKBOT 面板", PROFILE.card_brand + " 面板", 1),
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning("运维面板路由注册失败（不影响指令）：%s", exc)
            return False
        return True

    def close(self) -> Optional[asyncio.Future]:
        """停用入口、取消外呼，供宿主等待已经开工的文件操作收尾。"""
        if not self.closed:
            self.closed = True
            manager = getattr(self.p, "asset_packs", None)
            if manager is not None:
                manager.begin_close()
            self._data_test_cache.clear()
            self._asset_imports.clear()
            self._migration_previews.clear()
            with self._draft_lock:
                self._theme_drafts.clear()
            self._font_info.clear()
            if self._cache_timer is not None:
                self._cache_timer.cancel()
                self._cache_timer = None
            self._compare_results.clear()
            for token, job in list(self._compare_jobs.items()):
                if job["state"] != "running":
                    self._drop_compare_snapshot(token, job)
            pending = set(self._render_tasks) | set(self._overview_scans.values())
            for token, worker in list(self._compare_preparing.items()):
                if worker is None:
                    del self._compare_preparing[token]
                else:
                    pending.add(asyncio.shield(worker))
            for task in (*self._operations, self._compare_task, self._font_task):
                if task is not None and not task.done():
                    cancel_background_task(task)
                    pending.add(task)
            if not self._render_tasks:
                self._preview_r = None
            if pending:

                async def drain():
                    await asyncio.gather(*pending, return_exceptions=True)

                self._cleanup = asyncio.create_task(drain())
        return self._cleanup

    async def _wait_for_operation(self, operation, timeout=None):
        task = asyncio.create_task(operation)
        self._operations.add(task)
        try:
            result = await asyncio.wait_for(task, timeout)
            if self.closed:
                raise _PanelClosed
            return result
        except asyncio.CancelledError:
            if self.closed and task.cancelled():
                raise _PanelClosed from None
            raise
        finally:
            self._operations.discard(task)

    def _expire_caches(self):
        if self._cache_timer is not None:
            self._cache_timer.cancel()
        now = self._monotonic()
        deadlines = []

        def prune(cache, expires):
            for key, row in list(cache.items()):
                deadline = expires(row)
                if deadline <= now:
                    del cache[key]
                else:
                    deadlines.append(deadline)

        prune(self._data_test_cache, lambda row: row[0])
        prune(self._migration_previews, lambda row: row["expires"])
        prune(self._compare_results, lambda row: row["expires"])
        with self._draft_lock:
            prune(self._theme_drafts, lambda row: row[2])
        self._cache_timer = (
            asyncio.get_running_loop().call_later(min(deadlines) - now, self._expire_caches)
            if deadlines and not self.closed
            else None
        )

    # ---- 请求参数（新旧两种 request 代理都兼容；测试里可直接覆盖这两个方法） ----
    @staticmethod
    def _query(key: str, default: str = "") -> str:
        try:
            from astrbot.api.web import request
        except ImportError:  # 旧版 AstrBot：Quart 风格
            from quart import request
        try:
            return str(request.query.get(key, default))
        except AttributeError:
            return str(request.args.get(key, default))

    @staticmethod
    def _query_pairs():
        try:
            from astrbot.api.web import request
        except ImportError:
            from quart import request

            params = request.args
        else:
            params = getattr(request, "query_params", None)
            if params is None:
                params = getattr(request, "query", None)
            if params is None:
                params = getattr(request, "args", None)
        if hasattr(params, "multi_items"):
            return params.multi_items()
        if hasattr(params, "lists"):
            return ((key, value) for key, values in params.lists() for value in values)
        if hasattr(params, "getlist"):
            return ((key, value) for key in params.keys() for value in params.getlist(key))
        raise AssetPackError("invalid_request")

    @staticmethod
    async def _body(*, optional=False) -> dict:
        try:
            from astrbot.api.web import request

            data = await request.json(default=None)
        except ImportError:
            from quart import request

            data = await request.get_json(silent=True)
        if optional and data is None:
            return {}
        if not isinstance(data, dict):
            raise _PanelInputError("请提交 JSON 对象")
        return data

    def _gone(self) -> Optional[dict]:
        if self.closed:
            return _panel_error("panel.closed", "插件已停用或正在重载，请刷新页面")
        return None

    async def damage_engine_status(self):
        if (g := self._gone()) is not None:
            return g
        service = getattr(self.p, "damage_engine", None)
        if service is None:
            return _panel_error("engine.unavailable", "伤害引擎管理器不可用", ok=False)
        cfg = self.p.cfg or {}
        return {"ok": True, **service.status(cfg)}

    async def damage_engine_action(self):
        if (g := self._gone()) is not None:
            return g
        body = await self._body()
        if (g := self._gone()) is not None:
            return g
        service = getattr(self.p, "damage_engine", None)
        if service is None:
            return _panel_error("engine.unavailable", "伤害引擎管理器不可用", status=None, ok=False)
        cfg = self.p.cfg or {}
        if body.get("action") == "install" and body.get("confirmed") is True:
            port = damage_engine.portable_install_port(cfg, service)
            if not port:
                return _panel_error(
                    "engine.port_required", "请先保存本机引擎端口", status=None, ok=False
                )
            return {"ok": True, **service.install(dict(cfg, damage_engine_portable_port=port))}
        if body.get("action") == "check_release":
            return {"ok": True, **await service.check_portable_release(cfg)}
        if body.get("action") == "check":
            try:
                return await service.check(dict(cfg))
            except damage_engine.EngineError as exc:
                return _panel_error(
                    "engine.check_failed",
                    "伤害引擎检查失败",
                    status=None,
                    diagnostic=_panel_diagnostic(exc),
                    ok=False,
                )
        return _panel_error(
            "engine.invalid_action", "请选择检查，或确认下载部署", status=None, ok=False
        )
