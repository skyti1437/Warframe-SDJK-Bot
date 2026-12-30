# -*- coding: utf-8 -*-
"""实例级语言注册表与请求上下文。"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from functools import lru_cache
from itertools import count
from threading import Lock
from types import MappingProxyType
from typing import Iterator, TypeVar

from .logging_compat import logger

LANGS = ("zh", "en")
DEFAULT_LANG = "zh"
REGION = "intl"
TC_ALIASES = frozenset({"tc", "zh-tw", "zh-hant", "繁中", "繁體中文"})
TC_NATIVE_NAME = "繁體中文"
TC_LANGUAGE_COMMAND = "語言"
TC_DEFAULT_COMMAND = "預設"
TC_PRIME_PREFIX = "聖裝"
TC_PAGE_PATTERN = r"（第\s*(\d+)/(\d+)\s*頁(?:[，,]\s*共\s*(\d+)[^\d）]*)?）"
TC_INSTALL_GUIDE = "請在管理面板的語言選單選擇「繁體中文（安裝語言包）」。"
T = TypeVar("T")

_CODE = re.compile(r"[a-z][a-z0-9]{0,15}")
_HTML_CODE = re.compile(r"[a-zA-Z]{2,8}(?:-[a-zA-Z0-9]{1,8})*")
_RESERVED_SUFFIXES = frozenset({"pc", "ps", "xb", "sw", "w", "t", "r"})
_DE_ICON = r"<(?:[A-Z][A-Z0-9_]+|Retro_TM)>"
_DE_ICON_RUN = re.compile(r"[ \t]*(?:" + _DE_ICON + r"[ \t]*)+")


def strip_de_icons(value: str) -> str:
    """剥离客户端图标标记，只整理紧邻标记的水平空白。"""

    def spacing(match):
        start, end = match.span()
        spaced = match[0][0] in " \t" or match[0][-1] in " \t"
        return (
            " "
            if spaced
            and start
            and end < len(value)
            and not (value[start - 1] in "\r\n" or value[end] in "\r\n")
            else ""
        )

    return _DE_ICON_RUN.sub(spacing, value)


@dataclass(frozen=True)
class LocaleFormatting:
    layout: str = "standard"
    currency: str = "grouped"
    countdown: str = "compact"
    line_break: str = "word"

    def __post_init__(self):
        for name, allowed in (
            ("layout", ("standard", "traditional-chinese")),
            ("currency", ("grouped", "compact-wan")),
            ("countdown", ("compact", "localized")),
            ("line_break", ("word", "character")),
        ):
            if getattr(self, name) not in allowed:
                raise ValueError(name)


_LEGACY_TC_FORMATTING = LocaleFormatting("traditional-chinese", "compact-wan", "localized", "word")


@dataclass(frozen=True)
class LocaleSpec:
    id: str
    config_value: str
    html_lang: str
    native_name: str
    aliases: tuple[str, ...]
    suffixes: tuple[str, ...]
    wm: str = "en"
    community: str = "en"
    ui_fallback: str | None = "en"
    font_profile: str | None = None
    formatting: LocaleFormatting = LocaleFormatting()
    font_fallback: str | None = None

    def __post_init__(self):
        for name in ("id", "config_value", "html_lang", "native_name", "wm", "community"):
            if not isinstance(getattr(self, name), str):
                raise ValueError(name)
        for name in ("ui_fallback", "font_profile"):
            value = getattr(self, name)
            if value is not None and not isinstance(value, str):
                raise ValueError(name)
        for name in ("aliases", "suffixes"):
            value = getattr(self, name)
            if not isinstance(value, (list, tuple)) or any(
                not isinstance(entry, str) or not entry.strip() for entry in value
            ):
                raise ValueError(name)
            object.__setattr__(self, name, tuple(value))
        if (
            not _CODE.fullmatch(self.id)
            or not _CODE.fullmatch(self.config_value)
            or not _HTML_CODE.fullmatch(self.html_lang)
            or not self.native_name.strip()
            or not self.native_name.isprintable()
            or not self.suffixes
            or any(not _CODE.fullmatch(s) or s in _RESERVED_SUFFIXES for s in self.suffixes)
            or len(set(self.suffixes)) != len(self.suffixes)
            or self.wm
            not in (
                "en",
                "zh-hans",
                "zh-hant",
                "ko",
                "ru",
                "de",
                "fr",
                "es",
                "pt",
                "pl",
                "ja",
                "uk",
            )
            or self.community not in ("en", "zh")
            or (
                self.font_profile is not None
                and not re.fullmatch(r"[a-z][a-z0-9-]{0,47}", self.font_profile)
            )
        ):
            raise ValueError(self.id)


@dataclass(frozen=True)
class LocaleView:
    spec: LocaleSpec
    pack_id: str
    version: str
    terms: Mapping
    messages: Mapping
    panel: Mapping
    missing_ui: frozenset[str]
    term_values: Mapping = field(default_factory=lambda: MappingProxyType({}))
    term_sources: Mapping = field(default_factory=lambda: MappingProxyType({}))
    base_names: Mapping = field(default_factory=lambda: MappingProxyType({}))
    commands: Mapping = field(default_factory=lambda: MappingProxyType({}))
    command_aliases: Mapping = field(default_factory=lambda: MappingProxyType({}))
    command_filters: Mapping = field(default_factory=lambda: MappingProxyType({}))
    item_aliases: Mapping = field(default_factory=lambda: MappingProxyType({}))
    protocol: int = 1
    identity: object = field(default_factory=object, repr=False, compare=False)

    @property
    def generation(self):
        # identity distinguishes two valid snapshots even if the active version is unchanged.
        return self.pack_id, self.version, self.identity


_REGISTRY_REVISIONS = count()


class LocaleRegistry:
    def __init__(self, specs, views=(), catalog=()):
        views = tuple(views)
        by_id, configs, aliases, suffixes = {}, {}, {}, {}
        for spec in specs:
            if spec.id in by_id or spec.config_value in configs:
                raise ValueError(spec.id)
            by_id[spec.id] = spec
            configs[spec.config_value] = spec.id
            for alias in (spec.id, spec.config_value, spec.html_lang, *spec.aliases):
                key = alias.strip().casefold()
                if aliases.setdefault(key, spec.id) != spec.id:
                    raise ValueError(alias)
            for suffix in spec.suffixes:
                if suffix in suffixes:
                    raise ValueError(suffix)
                suffixes[suffix] = spec.id
        for spec in by_id.values():
            parent, seen = spec.ui_fallback, {spec.id}
            while parent is not None:
                if parent in seen or parent not in by_id:
                    raise ValueError(parent)
                seen.add(parent)
                parent = by_id[parent].ui_fallback
        self._specs = MappingProxyType(by_id)
        self._configs = MappingProxyType(configs)
        self._aliases = MappingProxyType(aliases)
        self._suffixes = MappingProxyType(suffixes)
        self._views = MappingProxyType({view.spec.id: view for view in views})
        shared, admin, filters, items = {}, {}, {}, {}
        for view in views:
            for target, source in (
                (shared, view.command_aliases),
                (admin, admin_aliases(view)),
                (filters, view.command_filters),
                (items, view.item_aliases),
            ):
                for key, value in source.items():
                    if target.setdefault(key, value) != value:
                        raise ValueError(f"conflicting locale alias: {key}")
        self.command_filters = MappingProxyType(filters)
        self.command_aliases = MappingProxyType(shared)
        self.admin_aliases = MappingProxyType(admin)
        self.catalog = MappingProxyType({desc.pack_id: desc.panel_locale for desc in catalog})
        self.pending_suffixes = MappingProxyType(
            {
                suffix: row.id
                for row in self.catalog.values()
                if row.id not in self._specs
                for suffix in row.suffixes
                if suffix not in self._suffixes
            }
        )
        self.revision = next(_REGISTRY_REVISIONS)

    @property
    def specs(self):
        return self._specs

    @property
    def configs(self):
        return self._configs

    @property
    def suffixes(self):
        return self._suffixes

    @property
    def views(self):
        return self._views

    def normalize(self, word):
        return self._aliases.get(word.strip().casefold()) if isinstance(word, str) else None

    def pending_locale(self, word):
        if self.normalize(word) or not isinstance(word, str):
            return None
        key = word.strip().casefold()
        return next(
            (
                row.id
                for row in self.catalog.values()
                if key
                in (
                    row.id,
                    row.config_value,
                    row.html_lang.casefold(),
                    *(alias.casefold() for alias in row.aliases),
                )
            ),
            "tc" if key in TC_ALIASES else None,
        )


ADMIN_COMMAND_WORDS = MappingProxyType(
    {
        "platform": "platform",
        "defaultplatform": "platform",
        "默认平台": "platform",
        "平台": "platform",
        "enable": "enable",
        "on": "enable",
        "开启": "enable",
        "disable": "disable",
        "off": "disable",
        "关闭": "disable",
        "status": "status",
        "状态": "status",
        "language": "language",
        "lang": "language",
        "语言": "language",
        "menu": "menu",
        "菜单": "menu",
        "disablecmd": "disablecmd",
        "禁用": "disablecmd",
        "enablecmd": "enablecmd",
        "启用": "enablecmd",
        "disabled": "disabled",
        "禁用列表": "disabled",
        "alias": "alias",
        "别名": "alias",
        "digest": "digest",
        "早报": "digest",
        "锚点": "anchor",
        "help": "help",
        "帮助": "help",
    }
)
ADMIN_RESET_WORDS = frozenset({"默认", "跟随", "default", "reset", "auto"})
ADMIN_ALIAS_OPERATION_WORDS = MappingProxyType(
    {
        "添加": "add",
        "删除": "remove",
        "列表": "list",
        "add": "add",
        "remove": "remove",
        "list": "list",
    }
)
_ADMIN_RESERVED_WORDS = (
    ADMIN_COMMAND_WORDS
    | ADMIN_ALIAS_OPERATION_WORDS
    | dict.fromkeys(ADMIN_RESET_WORDS, "reset")
    | {"reload": "reload"}
)


def admin_aliases(view):
    from .parser import command_word
    from .ui_messages import ADMIN_ALIAS_OPERATIONS, ADMIN_WORDS

    words = (*ADMIN_WORDS, *ADMIN_ALIAS_OPERATIONS, "language", "reset")
    aliases = {}
    for word in words:
        alias = view.messages.get("admin.word." + word)
        if alias is None:
            alias = view.messages.get("admin.tc_word." + word)
        if alias is None and view.spec.formatting.layout == "traditional-chinese":
            alias = {"language": TC_LANGUAGE_COMMAND, "reset": TC_DEFAULT_COMMAND}.get(word)
        if alias is None:
            continue
        key = command_word(alias)
        if key in _ADMIN_RESERVED_WORDS:
            if view.protocol == 2 and _ADMIN_RESERVED_WORDS[key] == word:
                # 历史包可重用同义内建词，分发器仍用内建映射。
                continue
            raise ValueError(alias)
        if not key or any(ch.isspace() for ch in key) or aliases.setdefault(key, word) != word:
            raise ValueError(alias)
    return aliases


_BUILTINS = (
    LocaleSpec(
        "zh",
        "cn",
        "zh-CN",
        "简体中文",
        ("zh-hans", "chinese", "中文", "简中"),
        ("cn", "zh"),
        wm="zh-hans",
        community="zh",
    ),
    LocaleSpec(
        "en", "en", "en", "English", ("eng", "english", "英文", "英语"), ("en",), ui_fallback=None
    ),
)
BUILTIN_REGISTRY = LocaleRegistry(_BUILTINS)
_REGISTRY = ContextVar("sdjk_locales", default=BUILTIN_REGISTRY)
_LANG = ContextVar("sdjk_lang", default=DEFAULT_LANG)

_PANEL_KEYS = frozenset({"heading", "sync_hint", "save_error"})
_PROTOCOL_MEMBERS = frozenset({"locale.json", "terms.json", "ui.json", "panel.json"})


def _unique_object(pairs):
    values = {}
    for key, value in pairs:
        if key in values:
            raise ValueError(key)
        values[key] = value
    return values


def _locale_spec(metadata, protocol):
    """协议 3 以显式上游服务、格式策略及可选字体策略声明能力。"""
    if protocol == 3:
        metadata.setdefault("aliases", [])
    for key in ("aliases", "suffixes"):
        if not isinstance(metadata.get(key), list):
            raise ValueError(key)
    if protocol == 3:
        upstream = metadata.pop("upstream_lang", None)
        formatting = metadata.pop("formatting", None)
        font = metadata.pop("font", None)
        if (
            not isinstance(upstream, dict)
            or upstream.keys() != {"wm", "community"}
            or not isinstance(formatting, dict)
            or formatting.keys() != {"layout", "currency", "countdown", "line_break"}
            or metadata.keys()
            - {
                "id",
                "config_value",
                "html_lang",
                "native_name",
                "aliases",
                "suffixes",
                "ui_fallback",
            }
        ):
            raise ValueError("locale.json")
        if "en" != metadata.get("ui_fallback", "en"):
            raise ValueError("ui_fallback")
        if font is not None and (
            not isinstance(font, dict)
            or font.keys() != {"pack_id", "fallback"}
            or not isinstance(font["pack_id"], str)
            or font["fallback"] != "text"
        ):
            raise ValueError("font")
        metadata.update(
            upstream,
            formatting=LocaleFormatting(**formatting),
            font_profile=font["pack_id"] if font else None,
            font_fallback=font["fallback"] if font else None,
        )
    elif protocol == 2 and metadata.get("id") == "tc":
        metadata.update(formatting=_LEGACY_TC_FORMATTING, font_fallback="text")
    try:
        return LocaleSpec(**metadata)
    except TypeError as exc:
        raise ValueError("locale.json") from exc


# 已发行语言包不含新增功能的面板文案。只补缺项，保留语言包自己的翻译。
TC_PANEL_ADDITIONS = {
    "field.de_prefer_ipv6.label": "直連 DE 官方世界狀態時優先使用 IPv6",
    "field.de_prefer_ipv6.hint": "預設關閉。開啟後，若官方位址同時提供 IPv6 和 IPv4，會先嘗試 IPv6，連線失敗或收到 HTTP 403 時改用 IPv4。僅影響此實例直連官方位址的請求，鏡像與代理維持原有行為。",
    "field.builtin_proxy_dns.label": "內建資料來源相容本機代理 Fake-IP（預設關閉）",
    "field.builtin_proxy_dns.hint": "僅在本機代理使用 198.18.0.0/15 Fake-IP 且內建來源遭拒時開啟。僅允許內建匿名 HTTPS 來源透過本機迴路代理連線，不影響自訂網址或帶驗證資訊的請求。",
    "field.riven_market_enabled.label": "wr / rm 同時查詢 Riven.Market 掛單（預設關閉）",
    "field.riven_market_enabled.hint": "預設只查 Warframe.Market。開啟後同時查詢 Riven.Market 公開首頁直購掛單並合併排序。請求間隔至少 15 秒，快取 5 分鐘，儲存後立即生效。",
    "freshness.item.natahgasa": "娜塔咖薩本週貨單",
    "freshness.used.natahgasa": "「娜塔咖薩」卡的本週貨單。過期後標明上期或等待更新，不自動順延。",
    "freshness.reason.natahgasa_current": "未到輪替時間",
    "freshness.reason.natahgasa_expired": "已過期或待更新，卡面標明上期或等待更新",
    "command.natahgasa.summary": "查看娜塔咖薩每週商店",
    "command.drops.summary": "雙向查詢本機掉落表與 MOD 效果",
    "command.wfplan.summary": "依人數、輪數及光體規劃 Prime 遺物路線",
    "command.today.summary": "彙整目前輪替與個人待辦事項",
    "command.checklist.summary": "管理個人每日與每週任務清單",
    "command.foundry.summary": "記錄個人 Prime 部件庫存與缺件清單",
    "command.mastery.summary": "手動記錄個人裝備練滿與精通進度",
    "registry.reason.natahgasa_invalid": "本週貨單過期或未通過驗證",
    "registry.reason.natahgasa_current": "尚未到期（expiry={expiry}）",
    "registry.reason.natahgasa_seed": "套件僅含靜態譯名目錄，每週貨單於執行時自動取得",
    "registry.reason.natahgasa_seed_invalid": "娜塔咖薩隨附的靜態譯名目錄無效",
    "refresh.label.natahgasa": "娜塔咖薩貨單",
    "community.label.natahgasa_week.json": "娜塔咖薩貨單",
}


def tc_panel_messages(rows):
    import re

    result = dict(TC_PANEL_ADDITIONS)
    aliases = set()
    for key, value in rows.items():
        legacy = re.fullmatch(
            r"word\.e_g_astrbot_data_plugin_data_(astrbot_plugin_[a-z0-9_]+)_riven_ocr_(models|runtime_bin_python)",
            key,
        )
        if legacy:
            from .profile import PLUGIN_ID

            key = "word.ocr_example_" + legacy[2]
            if isinstance(value, str):
                value = value.replace("/" + legacy[1] + "/", "/" + PLUGIN_ID + "/")
        if key in aliases:
            raise ValueError(f"panel.json: duplicate {key}")
        aliases.add(key)
        result[key] = value
    return result


@lru_cache(maxsize=1)
def _panel_fields():
    from pathlib import Path
    import json

    return json.loads(Path(__file__).with_name("panel_fields.json").read_bytes())


def validate_pack_messages(rows):
    """校验已经发布的翻译协议。不同控制台可自行扩充显示词条。"""
    import re

    expected = _panel_fields()
    if not {"heading", "sync_hint", "save_error", "assets.download_hint"} <= rows.keys():
        raise ValueError("panel.json: required messages")
    for key, value in rows.items():
        fields = sorted(set(re.findall(r"\{(?:\d+|[a-zA-Z_]\w*)\}", value)))
        if key not in expected or fields != expected[key]:
            raise ValueError(f"panel.json: {key}")


def _decode_locale(pack_id, snapshot, descriptor=None):
    from .game_terms import validate_indexed_terms, validate_terms
    from .parser import LEGACY_TC_OPTIONAL_ROUTES, validate_command_catalog
    from .ui_messages import validate_messages

    members = set(snapshot.members)
    if not _PROTOCOL_MEMBERS <= members:
        raise ValueError(pack_id)

    def read(member):
        result = json.loads(snapshot.read_bytes(member), object_pairs_hook=_unique_object)
        if not isinstance(result, dict):
            raise ValueError(member)
        return result

    metadata = read("locale.json")
    protocol = metadata.pop("protocol", None)
    if type(protocol) is not int or protocol not in (1, 2, 3):
        raise ValueError(pack_id)
    if protocol >= 2 and members != _PROTOCOL_MEMBERS | {"commands.json"}:
        raise ValueError(pack_id)
    spec = _locale_spec(metadata, protocol)
    if descriptor:
        display = descriptor.panel_locale
        if descriptor.locale_protocol != protocol and (
            descriptor.locale_protocol is not None or protocol == 3
        ):
            raise ValueError("locale protocol")
        if display and any(
            getattr(display, key) != getattr(spec, key)
            for key in ("id", "config_value", "html_lang", "native_name")
        ):
            raise ValueError("locale display")
        if protocol == 3 and (
            not display
            or display.suffixes != spec.suffixes
            or display.aliases != spec.aliases
            or display.font_pack_id != spec.font_profile
        ):
            raise ValueError("locale display")
    extensions = {}
    if protocol == 1:
        terms = validate_terms(read("terms.json"))
    else:
        terms, values, sources, base_names, item_aliases = validate_indexed_terms(
            read("terms.json"), legacy=protocol == 2
        )
        legacy_tc_compat = pack_id == "locale-tc" and protocol in (2, 3)
        commands, command_aliases, command_filters = validate_command_catalog(
            read("commands.json"),
            legacy=protocol == 2,
            allow_missing_routes=LEGACY_TC_OPTIONAL_ROUTES if legacy_tc_compat else frozenset(),
        )
        extensions = {
            "term_values": values,
            "term_sources": sources,
            "base_names": base_names,
            "commands": commands,
            "command_aliases": command_aliases,
            "command_filters": command_filters,
            "item_aliases": item_aliases,
        }
    legacy_tc = (pack_id, snapshot.version, protocol) == ("locale-tc", "1.0.0", 2)
    messages, missing = validate_messages(
        read("ui.json"), protocol=protocol, spec=spec, legacy_tc=legacy_tc
    )
    if protocol >= 2 and missing:
        raise ValueError(f"ui.json: missing {', '.join(sorted(missing))}")
    panel = read("panel.json")
    if pack_id == "locale-tc" and spec.id == "tc":
        panel = tc_panel_messages(panel)
    for key, value in panel.items():
        if not isinstance(value, str) or not value.strip() or not key:
            raise ValueError(key)
    if not _PANEL_KEYS <= panel.keys():
        raise ValueError(pack_id)
    if protocol == 3:
        validate_pack_messages(panel)
        if descriptor and display.download_hint != panel.get("assets.download_hint"):
            raise ValueError("locale download hint")
    if missing:
        logger.info(
            "Locale %s %s uses reviewed English for missing UI IDs: %s",
            spec.id,
            snapshot.version,
            ", ".join(sorted(missing)),
        )
    return LocaleView(
        spec,
        pack_id,
        snapshot.version,
        terms,
        messages,
        MappingProxyType(panel),
        missing,
        protocol=protocol,
        **extensions,
    )


def locale_registry(views, catalog=()):
    views = tuple(views)
    return LocaleRegistry((*_BUILTINS, *(view.spec for view in views)), views, catalog)


@lru_cache(maxsize=1)
def _riven_tc_view():
    from .paths import PKG_DATA, load_json

    data = load_json(PKG_DATA / "de/riven_tc_ui.json", required=True)
    return LocaleView(
        LocaleSpec(
            "tc",
            "tc",
            "zh-TW",
            TC_NATIVE_NAME,
            tuple(sorted(TC_ALIASES)),
            ("tc",),
            wm="zh-hant",
            community="zh",
            formatting=_LEGACY_TC_FORMATTING,
            font_profile="fonts-tc",
            font_fallback="text",
        ),
        "riven-tc",
        data["version"],
        MappingProxyType({}),
        MappingProxyType(data["messages"]),
        MappingProxyType({}),
        frozenset(),
        term_values=MappingProxyType(data["terms"]),
        protocol=2,
    )


def riven_tc_registry(locales):
    """仅为单次紫卡分析提供缺包时的繁中显示上下文。"""
    if "tc" in locales.views:
        return locales
    return locale_registry((*locales.views.values(), _riven_tc_view()))


@lru_cache(maxsize=1)
def _loadout_tc_view():
    from .loadout_names import catalog

    base = _riven_tc_view()
    names = catalog()
    return replace(
        base,
        pack_id="loadout-tc",
        messages=MappingProxyType({**base.messages, **names.get("messages", {})}),
        term_values=MappingProxyType({**base.term_values, **names.get("terms", {})}),
    )


def loadout_tc_registry(locales):
    """仅为本次配卡识别和复算提供随包繁中显示。"""
    if "tc" in locales.views:
        return locales
    return locale_registry((*locales.views.values(), _loadout_tc_view()))


class LocaleProvider:
    """从同一插件的受信活动包创建一个请求快照。"""

    def __init__(self, manager):
        self.manager = manager
        self._published = BUILTIN_REGISTRY
        self._publish_lock = Lock()
        self._observed: tuple[LocaleView, ...] = ()
        self._catalog = ()

    def release_cached_data(self):
        with self._publish_lock:
            self._published = BUILTIN_REGISTRY
            self._observed = self._catalog = ()

    def snapshot(self):
        if self.manager is None:
            return BUILTIN_REGISTRY
        with self._publish_lock, self.manager._snapshot_lock:
            return self._snapshot()

    def _snapshot(self):
        from .asset_packs import AssetPackError

        try:
            ids = self.manager.descriptor_ids("locale")
            catalog = self.manager.locale_catalog()
        except AssetPackError:
            ids, catalog = (), ()
        observed = tuple(
            view for pack_id in ids if (view := self.manager.locale_snapshot(pack_id)) is not None
        )
        unchanged_catalog = catalog == self._catalog
        if (
            unchanged_catalog
            and len(observed) == len(self._observed)
            and all(a is b for a, b in zip(observed, self._observed, strict=True))
        ):
            return self._published
        self._catalog = catalog

        active = observed
        accepted = []
        registry = locale_registry((), catalog)
        while active:
            deferred = []
            for view in active:
                if (
                    view.spec.ui_fallback is not None
                    and view.spec.ui_fallback not in registry.specs
                ):
                    deferred.append(view)
                    continue
                try:
                    views = [*accepted, view]
                    registry = locale_registry(views, catalog)
                except ValueError as exc:
                    logger.warning(
                        "Locale pack %s %s rejected: %s", view.pack_id, view.version, exc
                    )
                else:
                    accepted.append(view)
            if len(deferred) == len(active):
                for view in deferred:
                    logger.warning(
                        "Locale pack %s %s rejected: unresolved ui_fallback %s",
                        view.pack_id,
                        view.version,
                        view.spec.ui_fallback,
                    )
                break
            active = deferred
        self._observed = observed
        if (
            unchanged_catalog
            and len(accepted) == len(self._published.views)
            and all(self._published.views.get(view.spec.id) is view for view in accepted)
        ):
            return self._published
        self._published = registry
        return self._published

    async def request(self):
        import asyncio

        return await asyncio.to_thread(self.snapshot)


def registry() -> LocaleRegistry:
    return _REGISTRY.get()


@contextmanager
def use_registry(view: LocaleRegistry):
    token = _REGISTRY.set(view)
    try:
        yield view
    finally:
        _REGISTRY.reset(token)


def normalize_lang(word: object) -> str | None:
    return registry().normalize(word)


def coerce_lang(value: object) -> str:
    return normalize_lang(value) or DEFAULT_LANG


def tc_page_pattern():
    return _TC_PAGE_RE


_TC_PAGE_RE = re.compile(TC_PAGE_PATTERN)


def uses_tc_pack() -> bool:
    """兼容旧调用方的繁中排版能力。"""
    view = locale_view()
    return bool(view and view.term_values and view.spec.formatting.layout == "traditional-chinese")


def localized_commands():
    view = locale_view()
    return view.commands if view else {}


def required_font_pack(lang=None):
    spec = locale_spec(lang)
    return spec.font_profile if spec.font_fallback == "text" else None


def language_status(saved, locales=None, *, manager=None, cards=False, font_probe=None):
    """分别返回持久设置、请求语言与可执行的恢复动作。"""
    locales = locales if locales is not None else registry()
    saved = saved if isinstance(saved, str) and saved else None
    actual = locales.normalize(saved)
    status = {
        "saved_language": saved,
        "effective_language": actual or DEFAULT_LANG,
        "reason": None,
        "recovery_action": None,
    }
    if saved and not actual:
        status.update(reason="pack_unavailable", recovery_action="restore_language_pack")
    if cards and actual and (spec := locales.specs[actual]).font_fallback == "text":
        if (
            font_probe(manager, spec.font_profile) is None
            if font_probe is not None
            else manager is None or manager.snapshot_state(spec.font_profile) != "installed"
        ):
            status.update(reason="font_unavailable", recovery_action="restore_font_pack")
    return status


def install_guide(lang):
    if isinstance(lang, str) and lang.casefold() in TC_ALIASES:
        return TC_INSTALL_GUIDE
    row = next(
        (row for row in registry().catalog.values() if lang in (row.id, row.config_value)), None
    )
    return format_ui("language.pack_install_guide", language=row.native_name if row else lang)


def current_lang() -> str:
    return _LANG.get()


def locale_spec(lang=None) -> LocaleSpec:
    return registry().specs[coerce_lang(current_lang() if lang is None else lang)]


def locale_view(lang=None) -> LocaleView | None:
    return registry().views.get(locale_spec(lang).id)


def legacy_chinese_view():
    """旧跨语言词表与命令查询仍绑定已发布的首包。"""
    return registry().views.get("tc")


def tc_commands():
    """旧调用方可在内建语言上下文查询繁中命令目录。"""
    view = legacy_chinese_view()
    return view.commands if view else {}


def format_ui(message_id: str, **args) -> str:
    """使用当前请求语言的具名文案。"""
    from .ui_messages import ui

    return ui(message_id, **args)


def generation():
    view = locale_view()
    return view.generation if view else None


def upstream_lang(service: str, *, builtin_default=None) -> str:
    spec = locale_spec()
    if spec.id == "zh" and builtin_default is not None:
        return builtin_default
    if service == "wm":
        return spec.wm
    if service == "community":
        return spec.community
    raise ValueError(service)


def is_en() -> bool:
    """第三语言未键化的旧调用统一沿用英文兼容值。"""
    return current_lang() != "zh"


@contextmanager
def use_lang(lang: object) -> Iterator[str]:
    token = set_lang(lang)
    try:
        yield current_lang()
    finally:
        reset_lang(token)


def set_lang(lang: object):
    return _LANG.set(coerce_lang(lang))


def reset_lang(token) -> None:
    _LANG.reset(token)


async def localized_stream(stream, view, lang=None):
    """每次进入生成器时恢复请求上下文，yield 给调用方之前退出作用域。"""
    try:
        while True:
            with use_registry(view), use_lang(current_lang() if lang is None else lang):
                try:
                    result = await anext(stream)
                except StopAsyncIteration:
                    return
            yield result
    finally:
        with use_registry(view), use_lang(current_lang() if lang is None else lang):
            await stream.aclose()


def L(zh: T, en: T | None = None) -> T:  # noqa: N802
    return en if en is not None and is_en() else zh


def lang_suffix(lang: object) -> str:
    return locale_spec(lang).suffixes[0]


def lang_label(lang: object) -> str:
    spec = locale_spec(lang)
    if spec.id in LANGS:
        if locale_view():
            return format_ui("language.name." + spec.id)
        if is_en():
            return "English" if spec.id == "en" else "Chinese"
        return "英文" if spec.id == "en" else "中文"
    return spec.native_name


def saved_lang(value: object) -> str | None:
    """离线或未挂载时保留旧存档偏好。"""
    if not isinstance(value, str):
        return None
    return (
        normalize_lang(value)
        or registry().pending_locale(value)
        or (value if _CODE.fullmatch(value) else None)
    )
