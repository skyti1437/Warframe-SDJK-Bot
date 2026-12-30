"""Warframe 的异步数据入口。各来源实现位于 sources，调用方共享单个客户端。"""

from __future__ import annotations

import asyncio
import math
import time
from collections import OrderedDict
from itertools import count
from typing import Optional

from . import de_worldstate as de_worldstate, i18n, paths as paths
from .cache import TTLCache
from .logging_compat import logger as logger
from .riven_listings import LIST_URL as LIST_URL, Listings as Listings, RivenListings
from .rotation_refresh import RotationRefresh, FILES as _ROTATION_FILES
from .rotation_snapshots import (
    _ENGLISH_MONTHS as _ENGLISH_MONTHS,
    _parse_acrithis_observed as _parse_acrithis_observed,
    _parse_natahgasa_updated as _parse_natahgasa_updated,
    _weekly_window_ok as _weekly_window_ok,
    community_acrithis_ok as community_acrithis_ok,
    community_natahgasa_ok as community_natahgasa_ok,
    community_valence_newer as community_valence_newer,
    natahgasa_items_ok as natahgasa_items_ok,
    parse_community_valence as parse_community_valence,
    parse_wfhelper_valence as parse_wfhelper_valence,
)
from .sources.catalog import (
    _KITGUN_CHAMBER_ZH as _KITGUN_CHAMBER_ZH,
    _en_name_of_zh as _en_name_of_zh,
    _name_en_zh as _name_en_zh,
    _norm_name_key as _norm_name_key,
    _zh_name_of_en as _zh_name_of_en,
    fuzzy_hits as fuzzy_hits,
    load_aliases,
    localize_variant_en as localize_variant_en,
    release_catalog,
    store_item_zh as store_item_zh,
    store_items_path_variants as store_items_path_variants,
)
from .sources.community import (
    CommunitySource,
    _stamp_dt as _stamp_dt,
    community_static_issue as community_static_issue,
    community_static_ok as community_static_ok,
)
from .sources.endpoints import (
    _WIKI_BYTES as _WIKI_BYTES,
    _FLARE_ENVELOPE_BYTES as _FLARE_ENVELOPE_BYTES,
    _WIKI_TOTAL_SECONDS as _WIKI_TOTAL_SECONDS,
    ACRITHIS_CURRENT_URL as ACRITHIS_CURRENT_URL,
    ACRITHIS_REVISION_API as ACRITHIS_REVISION_API,
    ACRITHIS_WEEK_NAME as ACRITHIS_WEEK_NAME,
    COMMUNITY_ACRITHIS_URL as COMMUNITY_ACRITHIS_URL,
    COMMUNITY_ACRITHIS_URLS as COMMUNITY_ACRITHIS_URLS,
    COMMUNITY_BUDGET as COMMUNITY_BUDGET,
    COMMUNITY_COOLDOWN as COMMUNITY_COOLDOWN,
    COMMUNITY_FILES as COMMUNITY_FILES,
    COMMUNITY_NATAHGASA_URL as COMMUNITY_NATAHGASA_URL,
    COMMUNITY_NATAHGASA_URLS as COMMUNITY_NATAHGASA_URLS,
    COMMUNITY_PER_CHANNEL as COMMUNITY_PER_CHANNEL,
    COMMUNITY_RESULTS as COMMUNITY_RESULTS,
    COMMUNITY_SNAPSHOT_BASE as COMMUNITY_SNAPSHOT_BASE,
    COMMUNITY_STATIC as COMMUNITY_STATIC,
    COMMUNITY_STATIC_SCHEMA as COMMUNITY_STATIC_SCHEMA,
    COMMUNITY_VALENCE_API_URL as COMMUNITY_VALENCE_API_URL,
    COMMUNITY_VALENCE_URL as COMMUNITY_VALENCE_URL,
    COMMUNITY_VALENCE_URLS as COMMUNITY_VALENCE_URLS,
    DATA_DIR as DATA_DIR,
    DEFAULT_DE_WORLDSTATE,
    DEFAULT_ORACLE_BASE as DEFAULT_ORACLE_BASE,
    DEFAULT_WM_BASE,
    DEFAULT_WM_V2_BASE,
    DEFAULT_WORLDSTATE_BASE,
    DE_RIVEN_WEEKLY as DE_RIVEN_WEEKLY,
    FLARESOLR_URLS,
    NATAHGASA_REVISION_API as NATAHGASA_REVISION_API,
    NATAHGASA_WEEK_NAME as NATAHGASA_WEEK_NAME,
    NATAHGASA_WIKI_URL as NATAHGASA_WIKI_URL,
    RANKS_NAME as RANKS_NAME,
    RANK_MIN_COVERAGE as RANK_MIN_COVERAGE,
    RIVEN_RT_MANUAL_COOLDOWN as RIVEN_RT_MANUAL_COOLDOWN,
    RIVEN_RT_NAME as RIVEN_RT_NAME,
    RIVEN_RT_TOP_PRICES as RIVEN_RT_TOP_PRICES,
    RIVEN_WEEKLY_NAME as RIVEN_WEEKLY_NAME,
    ROTATION_PAGES as ROTATION_PAGES,
    ROTATION_REVISIONS_NAME as ROTATION_REVISIONS_NAME,
    ROTATION_REVISION_API as ROTATION_REVISION_API,
    STOREITEMS_ZH_NAME as STOREITEMS_ZH_NAME,
    TTL_DE_RAW as TTL_DE_RAW,
    TTL_FLARE as TTL_FLARE,
    TTL_RIVEN_WEEKLY as TTL_RIVEN_WEEKLY,
    TTL_WIKI as TTL_WIKI,
    TTL_WM_AUCTIONS as TTL_WM_AUCTIONS,
    TTL_WM_DUCATS as TTL_WM_DUCATS,
    TTL_WM_ITEMS as TTL_WM_ITEMS,
    TTL_WM_ORDERS as TTL_WM_ORDERS,
    TTL_WM_STATS as TTL_WM_STATS,
    TTL_WORLDSTATE_FAST as TTL_WORLDSTATE_FAST,
    TTL_WORLDSTATE_MID as TTL_WORLDSTATE_MID,
    USER_AGENT,
    VALENCE_REVISION_API as VALENCE_REVISION_API,
    WFHELPER_VALENCE_URL as WFHELPER_VALENCE_URL,
    WIKI_DISP_NAME as WIKI_DISP_NAME,
    WIKI_RAW_CODA as WIKI_RAW_CODA,
    WIKI_RAW_TENET as WIKI_RAW_TENET,
    _DE_RIVEN_PLATFORM,
    _ORACLE_HEADERS as _ORACLE_HEADERS,
    _REPO_SLUG as _REPO_SLUG,
    _WEEKLY_FAILURE_SECONDS as _WEEKLY_FAILURE_SECONDS,
    _WEEKLY_REFRESH_SECONDS as _WEEKLY_REFRESH_SECONDS,
    _WORLDSTATE_BUNDLE_SECTIONS as _WORLDSTATE_BUNDLE_SECTIONS,
    _de_riven_platform as _de_riven_platform,
    community_static_urls as community_static_urls,
    normalize_community_base,
    parse_de_worldstate_urls as parse_de_worldstate_urls,
    parse_url_list as parse_url_list,
)
from .sources.errors import (
    WarframeAPIError,
    _CommunityContentError as _CommunityContentError,
    _CommunitySnapshotRejected as _CommunitySnapshotRejected,
    _CommunitySnapshotTimeError as _CommunitySnapshotTimeError,
    _DEWorldstateRejected as _DEWorldstateRejected,
    _EXTERNAL_ONLY as _EXTERNAL_ONLY,
    _JSONResponseRejected as _JSONResponseRejected,
    _SourceURLRejected as _SourceURLRejected,
    _WMStatisticsFieldError as _WMStatisticsFieldError,
    _WMV1ContentError as _WMV1ContentError,
    _WikiRequestRejected as _WikiRequestRejected,
    _WikiRetryLater as _WikiRetryLater,
    _WorldstateFallbackError as _WorldstateFallbackError,
    error_source as error_source,
    public_error_text as public_error_text,
    redact_error_text as redact_error_text,
    refresh_receipt as refresh_receipt,
)
from .sources.http import (
    HTTPRequests,
    _MAX_JSON_RESPONSE_BYTES as _MAX_JSON_RESPONSE_BYTES,
    _wait_with_timeout as _wait_with_timeout,
    read_limited_body as read_limited_body,
    wm_retry_after_seconds as wm_retry_after_seconds,
)
from .sources.market import MarketSource, RewardPrices as RewardPrices
from .sources.market_names import (
    COMPONENT_WORDS as COMPONENT_WORDS,
    _RivenWeapons as _RivenWeapons,
    _WMItems as _WMItems,
    _tc_wm_display as _tc_wm_display,
    match_official_name as match_official_name,
    match_wm_normalized as match_wm_normalized,
    norm_wm_name as norm_wm_name,
    riven_query_tables as riven_query_tables,
    split_component_query as split_component_query,
)
from .sources.network import (
    PublicURLRejected as PublicURLRejected,
    _SourceHTTPClient,
    _SourcePolicy as _SourcePolicy,
    _clear_ssl_contexts,
    _get_ssl_context as _get_ssl_context,
    _order_pinned_ips as _order_pinned_ips,
    _public_ssl_context as _public_ssl_context,
    _source_policy as _source_policy,
    _source_url as _source_url,
    _ssl_policy as _ssl_policy,
    anyio as anyio,
    font_url_transport as font_url_transport,
    httpx,
    official_asset_proxy_transport as official_asset_proxy_transport,
    private_url_reason as private_url_reason,
    public_ip_address as public_ip_address,
    public_url_transport as public_url_transport,
    resolve_public_url as resolve_public_url,
)
from .sources.probe import SourceDiagnostics
from .sources.rankings import (
    RIVEN_RT_MAX_DISP as RIVEN_RT_MAX_DISP,
    RIVEN_RT_TOP_N as RIVEN_RT_TOP_N,
    _rank_candidate as _rank_candidate,
    riven_realtime_targets as riven_realtime_targets,
)
from .sources.revisions import RotationSources
from .sources.riven_reports import RivenReports, parse_de_riven_weekly as parse_de_riven_weekly
from .sources.snapshots import ReferenceTables, SnapshotStore, _SNAPSHOT_REPLACE_LOCK
from .sources.warframestat import WorldstateRows as WorldstateRows
from .sources.wiki import WikiSource
from .sources.worldstate import WorldstateSource


ROTATION_FILES = _ROTATION_FILES
_PRICE_VIEW_INSTANCES = count()


class WarframeClient(
    HTTPRequests,
    WorldstateSource,
    MarketSource,
    RivenReports,
    WikiSource,
    CommunitySource,
    RotationSources,
    SnapshotStore,
    SourceDiagnostics,
):
    """统一持有网络会话、并发限制和缓存，按上游分配取数职责。"""

    _community_generation = 0
    reference_tables: ReferenceTables | None = None

    def __init__(
        self,
        *,
        worldsource: str = "de",
        worldstate_base: str = DEFAULT_WORLDSTATE_BASE,
        de_worldstate_url: str = DEFAULT_DE_WORLDSTATE,
        de_prefer_ipv6: bool = False,
        wm_v2_base: str = DEFAULT_WM_V2_BASE,
        wm_base: str = DEFAULT_WM_BASE,
        timeout: float = 15.0,
        proxy: Optional[str] = None,
        cache: Optional[TTLCache] = None,
        language: str = "zh-hans",
        flare_enabled: bool = True,
        flare_urls: Optional[list[str]] = None,
        community_base: str = "",
        allow_private_urls: bool = False,
        builtin_proxy_dns: bool = False,
        wfhelper_valence: bool = False,
        reference_dir=None,
    ):
        if httpx is None:
            raise WarframeAPIError(
                "缺少依赖 httpx：请在 AstrBot 插件管理中安装依赖，或手动执行 pip install httpx"
            )
        self.worldsource = worldsource if worldsource in ("de", "warframestat") else "de"
        self.worldstate_base = worldstate_base.rstrip("/")
        self.de_worldstate_url = de_worldstate_url
        self.de_prefer_ipv6 = de_prefer_ipv6 is True
        self.wm_v2_base = wm_v2_base.rstrip("/")
        self.wm_base = wm_base.rstrip("/")
        self.language = language
        # FlareSolverr：开关 + 候选地址（面板可填；没填就用内置默认值）
        self._flare_enabled = bool(flare_enabled)
        self._flare_urls = list(flare_urls) if flare_urls else list(FLARESOLR_URLS)
        # 社区快照地址：留空 = 本项目 bot-data（raw + 两个 jsDelivr 镜像）；填了就只用它
        #   （用户不想用我们的数据时自建，目录下放同名文件：valence.json / arb_ratings.json …）
        self.community_base = normalize_community_base(community_base)
        self.allow_private_urls = allow_private_urls is True
        self.builtin_proxy_dns = builtin_proxy_dns is True
        # 元素加成可选第三方通道 WFHelper（后台开关，默认关）：开了就排在社区快照前面
        self.wfhelper_valence = bool(wfhelper_valence)
        # 缓存上次成功的社区主机，并冷却失败主机，避免多个快照重复等待同一主机超时。
        self._comm_good_host: Optional[str] = None
        self._comm_cool: dict[str, float] = {}
        # 社区快照采用记录（2026-10-17 批次 B「全链路健康记录」插件侧）：文件名 → 最近一次检查的结论、
        #   走的通道、数据自身时间、原因。运维面板「数据」页展示；只在内存里，重启清空（这是「本进程看到了什么」）。
        self.community_log: dict[str, dict] = {}
        self.reference_tables = (
            ReferenceTables(reference_dir, self) if reference_dir is not None else None
        )
        self._owns_cache = cache is None
        self.cache = cache or TTLCache(maxsize=1024)
        self._price_view_instance = next(_PRICE_VIEW_INSTANCES)
        self._proxy = proxy or None
        self._default_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        self._public_clients = set()
        self._http = _SourceHTTPClient(
            public_client=self._public_source_client,
            timeout=httpx.Timeout(timeout),
            follow_redirects=True,
            headers=self._default_headers,
            proxy=self._proxy,
        )
        self._flare_url = ""  # FlareSolverr 可用地址（首次连通后记忆）
        self._flare_cache: dict[str, tuple[float, float, str]] = {}
        self._wiki_source_cache: dict[str, tuple[float, float, str]] = {}
        # 近期被 WM 返回 400 的武器，生成本次空挂单的提示。
        self._lich_unsupported: dict[str, None] = {}
        self._aliases = load_aliases()
        self._wm_item_tables = OrderedDict()
        self._wm_item_table_lock = asyncio.Lock()
        self._riven_tables = OrderedDict()
        self._riven_table_lock = asyncio.Lock()
        self._weekly_locks = {plat: asyncio.Lock() for plat in set(_DE_RIVEN_PLATFORM.values())}
        self._weekly_tasks = {}
        self._weekly_forced = set()
        self._weekly_cooldowns = {}
        self._wm_lock = asyncio.Lock()
        self._wm_last = -math.inf
        self._wm_slots = asyncio.Semaphore(3)
        self._wm_gate_timeout = min(15.0, max(0.0, timeout))
        self._wm_auction_tokens = self.WM_AUCTION_CAPACITY
        self._wm_auction_updated = time.monotonic()
        self._wm_auction_cool_until = 0.0
        self._valence_refresh_lock = asyncio.Lock()
        self._natahgasa_refresh_lock = asyncio.Lock()
        self.rotation_refresh = RotationRefresh(self)
        self._riven_listings = RivenListings(self._listing_stream)
        self._parse_lock = asyncio.Lock()
        self._ws_parse_registry: i18n.LocaleRegistry | None = None
        self._ws_parsed: dict[tuple, tuple[dict, dict, float, tuple | None]] = {}
        self._ws_parse_tasks: dict[tuple, asyncio.Task] = {}
        self._ws_lock = asyncio.Lock()
        self._de_url_retry_at: dict[str, float] = {}
        self._de_denied_urls: set[str] = set()
        self._de_retry_at = 0.0
        self._de_retry_allows_private = self.allow_private_urls
        self._ws_failure_until: dict[str, tuple[float, str, bool | None]] = {}
        self._ws_last_good: dict[str, dict] = {}
        self._world_receipt = None

    async def warm_reference_tables(self, *, market: bool):
        """复用已有轮询检查有效期。首启时两份 WM 表由预热任务负责。"""
        from . import arbi

        requests = [arbi.fetch_tables(self), self.steel_path_incursions("pc")]
        if market:
            requests.extend((self.wm_items(), self.wm_riven_weapons()))
        await asyncio.gather(*requests, return_exceptions=True)

    def _lang_code(self) -> str:
        """上游请求用的语言码：英文模式发 en，否则沿用构造时的语言（默认 zh-hans）。"""
        return i18n.upstream_lang("wm", builtin_default=self.language)

    def begin_close(self) -> None:
        """同步封住新请求和新抓取；宿主在扫描旧任务之前调用。"""
        with _SNAPSHOT_REPLACE_LOCK:
            self._closing = True

    def _ensure_open(self) -> None:
        if getattr(self, "_closing", False) or getattr(self, "_closed", False):
            raise WarframeAPIError("客户端已关闭或正在关闭（插件已卸载或正在重载），本次请求未发出")

    def release_cached_data(self):
        for table in (
            self._wm_item_tables,
            self._riven_tables,
            self._ws_parsed,
            self._ws_last_good,
            self._wiki_source_cache,
            self._flare_cache,
        ):
            table.clear()
        self._ws_parse_registry = None
        self._world_receipt = None
        if self.reference_tables is not None:
            self.reference_tables.entries.clear()
        if self._owns_cache:
            self.cache.drop_prefix("")

    async def close(self) -> None:
        self.begin_close()
        self._closed = True
        crawls = [
            task
            for name in ("_rank_crawl_task", "_riven_rt_crawl_task")
            if (task := getattr(self, name, None)) is not None and not task.done()
        ]
        crawls.extend(self._weekly_tasks.values())
        crawls.extend(self.rotation_refresh.jobs.values())
        if self.reference_tables is not None:
            crawls.extend(self.reference_tables.jobs.values())
        for task in crawls:
            task.cancel()
        try:
            # 解析线程不能随调用方取消；关闭入口后，等正在使用本代数据的任务退出。
            await asyncio.gather(
                *(asyncio.shield(task) for task in (*crawls, *self._ws_parse_tasks.values())),
                return_exceptions=True,
            )
        finally:
            await asyncio.gather(
                self._http.aclose(), *(client.aclose() for client in self._public_clients)
            )


def _release_cached_data():
    release_catalog()
    _clear_ssl_contexts()
