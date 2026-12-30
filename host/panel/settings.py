"""分组配置、界面语言、保存与即时应用。"""

from __future__ import annotations

import asyncio
from dataclasses import asdict

from .operations import _panel_diagnostic, _panel_error, _write_config_changes
from .preferences import (
    FIELD_PLATFORMS,
    PANEL_LANGUAGE,
    PANEL_LANGUAGE_INITIALIZED,
    PANEL_ONLY_KEYS,
    PLATFORM_LABELS,
    SETTINGS_GROUPS,
    _FieldError,
    _field_message_keys,
    _settings_errors,
    coerce_setting,
)
from .runtime import (
    AssetPackError,
    _global_disabled_commands,
    damage_engine,
    i18n,
    load_schema,
    locale_fonts,
    logger,
    normalize_community_base,
    parse_de_worldstate_urls,
    private_url_reason,
    ui,
)


class SettingsRoutes:
    async def _locale_registry(self):
        provider = getattr(self.p, "locales", None)
        return await provider.request() if provider else i18n.registry()

    @staticmethod
    def _effective_schema(locales):
        schema = load_schema()
        if "default_language" in schema:
            schema["default_language"] = dict(
                schema["default_language"],
                options=list(locales.configs),
                labels=[locales.specs[locale].native_name for locale in locales.configs.values()],
            )
        return schema

    async def settings(self):
        if (g := self._gone()) is not None:
            return g
        locales = await self._locale_registry()
        schema = self._effective_schema(locales)
        cfg = getattr(self.p, "cfg", {}) or {}
        seen: set[str] = set()
        groups = []
        for title, keys in SETTINGS_GROUPS + [("其他", [k for k in schema])]:
            keys = [*self.extra_settings.get(title, ()), *keys]
            fields = []
            for k in keys:
                if k not in schema or k in seen or k in PANEL_ONLY_KEYS:
                    continue
                seen.add(k)
                spec = schema[k]
                secret = spec.get("secret") is True
                kind = spec.get("type", "string")
                default = spec.get("default")
                value = cfg.get(k, default)
                if k == "damage_engine_mode" and value == "builtin":
                    value = default
                if k == "de_worldstate_url":
                    kind = "list"
                    default = parse_de_worldstate_urls(default)
                    value = parse_de_worldstate_urls(value)
                fields.append(
                    {
                        "key": k,
                        "type": kind,
                        "label": spec.get("description", k),
                        "hint": spec.get("hint", ""),
                        **_field_message_keys(k),
                        "options": spec.get("options"),
                        "option_catalog": [
                            {
                                "value": value,
                                "label_key": spec.get("option_message_keys", {}).get(value),
                            }
                            for value in spec.get("options", ())
                        ],
                        **(
                            {
                                "option_labels": {
                                    spec.config_value: spec.native_name
                                    for spec in locales.specs.values()
                                }
                            }
                            if k == "default_language"
                            else {}
                        ),
                        "provider": spec.get("_special") == "select_provider",
                        "default": None if secret else default,
                        "value": None if secret else value,
                        **({"secret": True, "configured": bool(value)} if secret else {}),
                        "reload": k in self.reload_keys,
                        "platforms": FIELD_PLATFORMS.get(k, []),
                    }
                )
            if fields:
                groups.append({"title": title, "fields": fields})
        choice = cfg.get("panel_platforms") or []
        return {
            "groups": groups,
            "field_catalog": {key: _field_message_keys(key) for key in schema},
            "disabled_commands": sorted(_global_disabled_commands(cfg)),
            "providers": self._provider_ids(),
            "platform_info": {
                "detected": self._enabled_platforms(),
                "labels": PLATFORM_LABELS,
                "choice": [x for x in choice if x in PLATFORM_LABELS]
                if isinstance(choice, list)
                else [],
            },
        }

    async def panel_language(self):
        if (g := self._gone()) is not None:
            return g
        locales = await self._locale_registry()
        manager = getattr(self.p, "asset_packs", None)
        packs = []
        catalog_error = None
        if manager is not None:
            try:
                for descriptor in manager.locale_catalog():
                    pack_id = descriptor.pack_id
                    if descriptor.panel_locale:
                        packs.append(
                            {
                                **{
                                    key: value
                                    for key, value in asdict(descriptor.panel_locale).items()
                                    if key not in {"aliases", "suffixes"}
                                },
                                "pack_id": pack_id,
                                "archive_bytes": descriptor.archive_max_bytes,
                                "font_archive_bytes": (
                                    manager._descriptor(
                                        descriptor.panel_locale.font_pack_id
                                    ).archive_max_bytes
                                    if descriptor.panel_locale.font_pack_id
                                    else 0
                                ),
                            }
                        )
            except AssetPackError as exc:
                logger.warning("面板语言包目录读取失败：%s", exc.code)
                catalog_error = {
                    "code": "assets.catalog_unavailable",
                    "params": {"cause": exc.code},
                }
        cfg = getattr(self.p, "cfg", None) or {}
        language = cfg.get(PANEL_LANGUAGE)
        options = []
        with i18n.use_registry(locales):
            for spec in locales.specs.values():
                view = locales.views.get(spec.id)
                texts = {
                    key: view.panel[key] if view else ui(f"panel.{key}", spec.id)
                    for key in ("heading", "sync_hint", "save_error")
                }
                options.append(
                    {
                        "id": spec.id,
                        "config_value": spec.config_value,
                        "html_lang": spec.html_lang,
                        "native_name": spec.native_name,
                        **texts,
                        **(
                            {"layout": spec.formatting.layout, "pack_id": view.pack_id}
                            if view
                            else {}
                        ),
                    }
                )
        saved_card = cfg.get("default_language")
        panel_status = i18n.language_status(language, locales)
        card_status = await asyncio.to_thread(
            i18n.language_status,
            saved_card,
            locales,
            manager=manager,
            cards=True,
            font_probe=locale_fonts,
        )
        result = {
            "language": (
                locales.specs[panel_status["effective_language"]].config_value
                if panel_status["saved_language"]
                else ""
            ),
            **panel_status,
            "sync_card_language": cfg.get(PANEL_LANGUAGE_INITIALIZED) is not True,
            "card_language": card_status["effective_language"],
            "card_language_status": card_status,
            "available_locales": options,
            "installable_locales": [pack for pack in packs if pack["id"] not in locales.specs],
            "language_packs": packs,
            "dictionary_version": "1",
            "catalog_error": catalog_error,
            "dictionaries": {key: dict(view.panel) for key, view in locales.views.items()},
        }
        if panel_status["reason"]:
            result["panel_fallback"] = {
                "code": "locale.pack_unavailable",
                "params": {"language": language},
            }
        if card_status["reason"] == "pack_unavailable":
            result["card_fallback"] = {
                "code": "locale.card_pack_unavailable",
                "params": {"language": saved_card},
            }
        return result

    async def settings_save(self):
        """校验后写回插件配置（AstrBotConfig.save_config）；能即时生效的同步到运行中的实例。"""
        if (g := self._gone()) is not None:
            return g
        body = await self._body()
        if (g := self._gone()) is not None:
            return g
        locales = await self._locale_registry()
        initial = "initial_language" in body
        if initial:
            language = body["initial_language"]
            if (
                "changes" in body
                or not isinstance(language, str)
                or language not in locales.configs
            ):
                return _panel_error(
                    "invalid_language",
                    "首次语言选择无效",
                    message_key="error.settings.initial_language_invalid",
                )
            changes = {PANEL_LANGUAGE: language}
        else:
            changes = body.get("changes")
        if not isinstance(changes, dict) or not changes:
            return _panel_error("settings.empty", "没有要保存的改动")
        schema = self._effective_schema(locales)
        clean, errors = {}, {}
        for k, v in changes.items():
            if k == PANEL_LANGUAGE and (not isinstance(v, str) or v not in locales.configs):
                errors[k] = _FieldError(
                    "invalid_choice", "界面语言无效", choices=list(locales.configs)
                )
                continue
            if k == PANEL_LANGUAGE_INITIALIZED:
                errors[k] = _FieldError("initial_language_only", "该项由首次语言选择管理")
                continue
            if k == "vision_routes_isolated":
                errors[k] = _FieldError("migration_only", "请通过迁移预览与确认操作更改隔离状态")
                continue
            if k == "disabled_commands":
                errors[k] = _FieldError("command_switch_only", "请通过指令开关页面管理")
                continue
            if k not in schema:
                errors[k] = _FieldError("unknown", "未知配置项")
                continue
            try:
                clean[k] = coerce_setting(schema[k], v, key=k)
            except _FieldError as exc:
                errors[k] = exc
            except ValueError as exc:
                errors[k] = _FieldError("out_of_range", str(exc))
        if errors:
            return _settings_errors(errors)
        if self._save_lock.locked() and not initial:
            return _panel_error(
                "save_busy", "上一次保存还没结束", message_key="error.settings.save_busy"
            )
        async with self._save_lock:
            if {PANEL_LANGUAGE, "default_language"} & clean.keys():
                locales = await self._locale_registry()
            if (g := self._gone()) is not None:
                return g
            conf = getattr(self.p, "_config", None)
            if conf is None or not hasattr(conf, "save_config"):
                return _panel_error(
                    "settings.config_unavailable",
                    "拿不到插件配置对象，请在 AstrBot 的插件配置页修改",
                )
            # 已开着的旧首选弹框只能读取先保存的偏好，不能覆盖另一窗口的新设置。
            prior_language = conf.get(PANEL_LANGUAGE)
            if initial and isinstance(prior_language, str) and prior_language in locales.configs:
                return {"saved": [], "need_reload": [], PANEL_LANGUAGE: prior_language}
            if any(
                clean[key] not in locales.configs
                for key in (PANEL_LANGUAGE, "default_language")
                if key in clean
            ):
                return _panel_error(
                    "invalid_language",
                    "界面语言无效",
                    message_key="error.settings.invalid_language",
                )
            if (
                PANEL_LANGUAGE in clean
                and not prior_language
                and conf.get(PANEL_LANGUAGE_INITIALIZED) is not True
            ):
                clean.setdefault("default_language", clean[PANEL_LANGUAGE])
            community_base = clean.get("community_data_url")
            client = getattr(self.p, "client", None)
            allow_private = clean.get(
                "allow_private_urls",
                conf.get("allow_private_urls", getattr(client, "allow_private_urls", False)),
            )
            if community_base and not allow_private:
                try:
                    why = await asyncio.wait_for(private_url_reason(community_base), timeout=5)
                except asyncio.TimeoutError:
                    why = "域名解析超时"
                if (g := self._gone()) is not None:
                    return g
                if why:
                    return _settings_errors(
                        {
                            "community_data_url": _FieldError(
                                "community_url_not_public",
                                why,
                            )
                        }
                    )
            network_keys = (
                "damage_engine_url",
                "damage_engine_token",
                "damage_engine_network_policy",
            )
            if clean.keys() & set(network_keys):
                valid, reason = damage_engine.validate_damage_engine_network_config(
                    *(clean.get(k, conf.get(k, schema[k]["default"])) for k in network_keys)
                )
                if not valid:
                    field = next(k for k in network_keys if k in clean)
                    return _settings_errors(
                        {field: _FieldError(reason, str(damage_engine._policy_error(reason)))}
                    )
            saved = sorted(clean)
            if "default_language" in clean:
                clean[PANEL_LANGUAGE_INITIALIZED] = True
            service = getattr(self.p, "damage_engine", None)
            previous_port = damage_engine.portable_install_port(
                getattr(self.p, "cfg", None), service
            )
            try:
                _write_config_changes(conf, clean)
            except Exception as exc:  # noqa: BLE001
                return _panel_error(
                    "save_failed",
                    "写配置失败",
                    message_key="error.settings.save_failed",
                    diagnostic=_panel_diagnostic(exc),
                )
            self._apply_live(clean)
            self._migration_previews.clear()
            port = damage_engine.portable_install_port(getattr(self.p, "cfg", None), service)
            if port != previous_port and service is not None:
                await service.reconfigure_portable(port)
        need = [k for k in saved if k in self.reload_keys]
        logger.info("面板保存设置：%s（需重载 %s）", saved, need)
        result = {"saved": saved, "need_reload": need}
        if PANEL_LANGUAGE in clean:
            result[PANEL_LANGUAGE] = clean[PANEL_LANGUAGE]
        normalized = {
            key: clean[key]
            for key in clean.keys()
            & {"community_data_url", "damage_engine_mode", "damage_engine_url"}
            if schema[key].get("secret") is not True
        }
        if normalized:
            result["values"] = normalized
        return result

    def _apply_live(self, clean: dict) -> None:
        """同步到运行中的实例：cfg 快照 + 几个在 __init__ 里缓存成属性的值。"""
        p = self.p
        cfg = getattr(p, "cfg", None)
        if isinstance(cfg, dict):
            cfg.update(clean)
        if "render_mode" in clean:
            p.render_mode = clean["render_mode"]
        if "page_size" in clean and clean["page_size"] > 0:
            p.page_size = clean["page_size"]
        if "push_interval" in clean and getattr(p, "push", None) is not None:
            p.push.interval = max(15, clean["push_interval"])
        if "display_timezone" in clean and getattr(p, "push", None) is not None:
            p.push.display_timezone = clean["display_timezone"]
        client = getattr(p, "client", None)
        if client is None:
            return
        if "de_prefer_ipv6" in clean:
            client.de_prefer_ipv6 = clean["de_prefer_ipv6"] is True
        source_changed = False
        for key in ("allow_private_urls", "builtin_proxy_dns", "wfhelper_valence"):
            if key in clean and bool(clean[key]) != getattr(client, key, False):
                setattr(client, key, bool(clean[key]))
                source_changed = True
        if "community_data_url" in clean:
            base = normalize_community_base(clean["community_data_url"])
            if base != getattr(client, "community_base", ""):
                client.community_base = base
                source_changed = True
                client._comm_good_host = None
                client._comm_cool = {}
                client.community_log = {}
                cache = getattr(client, "cache", None)
                if hasattr(cache, "drop_prefix"):
                    cache.drop_prefix("community:")
        if source_changed:
            client._community_generation = getattr(client, "_community_generation", 0) + 1
