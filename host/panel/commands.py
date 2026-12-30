"""命令统计、启用项和配置代际。"""

from __future__ import annotations

import time
import uuid

from .operations import _panel_error, _write_config_changes
from .runtime import (
    COMMAND_ALIASES,
    COMMAND_ALIASES_EN,
    COMMAND_CATALOG,
    DEFAULT_DISABLED_COMMANDS,
    ENGINE_REQUIRED_COMMANDS,
    GLOBAL_PROTECTED_COMMANDS,
    _COMMAND_GROUPS,
    _global_disabled_commands,
    damage_engine,
    logger,
)


class CommandRoutes:
    @staticmethod
    def _command_catalogs(locales):
        return {
            lang: {
                key: {"label": row.label, "summary": row.summary, "aliases": row.aliases}
                for key, row in view.commands.items()
            }
            for lang, view in locales.views.items()
        }

    async def command_stats(self):
        if (gone := self._gone()) is not None:
            return gone
        stats = getattr(self.p, "command_stats", None)
        now = time.time()

        def named_rows(days):
            rows = []
            for row in stats.summary(days, now) if stats is not None else []:
                key = row["command"]
                command = COMMAND_CATALOG.get(key)
                rows.append(
                    {
                        **row,
                        "name_zh": command.name if command else key,
                        "name_en": command.name_en if command else key,
                        "label_key": f"command.{key}.label",
                    }
                )
            return rows

        return {
            "retention_days": 30,
            "timezone": "UTC",
            "latency_scope": "handler",
            "latency_unit": "ms",
            "catalogs": self._command_catalogs(await self._locale_registry()),
            "last_7_days": named_rows(7),
            "last_30_days": named_rows(30),
        }

    def _command_snapshot(self):
        disabled = _global_disabled_commands(getattr(self.p, "cfg", None))
        revision = next(reversed(self._command_history), None)
        if revision is None or disabled != self._command_history[revision]:
            revision = uuid.uuid4().hex
            self._command_history[revision] = disabled
            if len(self._command_history) > 64:
                oldest = next(iter(self._command_history))
                del self._command_history[oldest]
        return revision, disabled

    def _engine_ready(self) -> bool:
        return damage_engine.engine_ready(
            getattr(self.p, "cfg", None), getattr(self.p, "damage_engine", None)
        )

    async def commands_config(self):
        if (gone := self._gone()) is not None:
            return gone
        revision, disabled = self._command_snapshot()
        # 新版页面自行回传修订号。旧页面只回传整张开关表。
        try:
            versioned = self._query("format") == "delta"
        except (ImportError, RuntimeError):  # 直接调用，无宿主 HTTP 请求上下文
            versioned = False
        if not versioned:
            # 旧客户端不带表单 ID。不同读者看到过相反状态的键，整表无法表达
            # 它是有意改回还是陈旧字段；其余键仍可按最近一次读取的基线合并。
            if self._legacy_command_form is not None:
                self._legacy_ambiguous_keys.update(self._legacy_command_form[1] ^ disabled)
            self._legacy_command_form = revision, disabled
        groups = []
        for (group_id, name, name_en), commands in _COMMAND_GROUPS.items():
            rows = []
            for command in commands:
                key = command.key
                aliases = COMMAND_ALIASES[key]
                aliases_en = COMMAND_ALIASES_EN.get(key, set()) | {
                    alias for alias in aliases if alias.isascii()
                }
                rows.append(
                    {
                        **command._asdict(),
                        "group": name,
                        "group_id": group_id,
                        "label_key": f"command.{key}.label",
                        "summary_key": f"command.{key}.summary",
                        "aliases": sorted(aliases - {command.name, key}),
                        "aliases_en": sorted(aliases_en - {key}),
                        "enabled": key not in disabled,
                        "locked": key in GLOBAL_PROTECTED_COMMANDS,
                        "requires_engine": key in ENGINE_REQUIRED_COMMANDS,
                    }
                )
            groups.append(
                {
                    "id": group_id,
                    "label_key": f"commands.group.{group_id}",
                    "name": name,
                    "name_en": name_en,
                    "commands": rows,
                }
            )
        total = len(COMMAND_ALIASES)
        return {
            "revision": revision,
            "groups": groups,
            "catalogs": self._command_catalogs(await self._locale_registry()),
            "disabled": sorted(disabled),
            "default_disabled": sorted(DEFAULT_DISABLED_COMMANDS),
            "engine_ready": self._engine_ready(),
            "counts": {
                "total": total,
                "enabled": total - len(disabled),
                "disabled": len(disabled),
                "locked": len(GLOBAL_PROTECTED_COMMANDS),
            },
        }

    async def commands_config_save(self):
        if (gone := self._gone()) is not None:
            return gone
        body = await self._body()
        if (gone := self._gone()) is not None:
            return gone
        async with self._save_lock:
            if (gone := self._gone()) is not None:
                return gone
            revision, current = self._command_snapshot()
            source = body.get("revision")
            edits = body.get("changes")
            if "changes" in body:
                if (
                    not isinstance(source, str)
                    or not isinstance(edits, dict)
                    or any(
                        key not in COMMAND_ALIASES or type(value) is not bool
                        for key, value in edits.items()
                    )
                ):
                    return _panel_error(
                        "commands.invalid_delta", "请提交配置修订号与改动键的禁用状态"
                    )
            else:
                values = body.get("disabled")
                if not isinstance(values, list) or any(
                    not isinstance(key, str) or key not in COMMAND_ALIASES for key in values
                ):
                    return _panel_error("commands.invalid_list", "请提交只含有效主指令键的禁用列表")
                if protected := sorted(GLOBAL_PROTECTED_COMMANDS.intersection(values)):
                    return _panel_error(
                        "commands.protected",
                        "核心必留指令无法关闭",
                        params={"command": protected[0]},
                    )
                if "revision" not in body:
                    source = self._legacy_command_form[0] if self._legacy_command_form else revision
                    if (
                        source not in self._command_history
                        or self._legacy_ambiguous_keys.intersection(current ^ set(values))
                    ):
                        return _panel_error(
                            "legacy_revision_required",
                            "旧版整表没有修订号，无法区分其他窗口的改动。请用新版指令开关面板重新提交。",
                            message_key="error.commands.legacy_revision_required",
                            revision=revision,
                            disabled=sorted(current),
                        )

            if not isinstance(source, str) or source not in self._command_history:
                return _panel_error(
                    "revision_unavailable",
                    "无法确认表单基线，请核对最新配置",
                    message_key="error.commands.revision_unavailable",
                    revision=revision,
                    disabled=sorted(current),
                )
            base = self._command_history[source]
            if edits is None:
                target = frozenset(values)
                edits = {key: key in target for key in base ^ target}
            if protected := sorted(
                key for key, value in edits.items() if value and key in GLOBAL_PROTECTED_COMMANDS
            ):
                return _panel_error(
                    "commands.protected", "核心必留指令无法关闭", params={"command": protected[0]}
                )

            # 已经达到相同目标的重复提交幂等。也识别期间被改动后又改回的键。
            newer = list(self._command_history)
            touched = set().union(
                *(base ^ self._command_history[k] for k in newer[newer.index(source) + 1 :])
            )
            clashes = [key for key in edits if key in touched and edits[key] != (key in current)]
            if clashes:
                return _panel_error(
                    "revision_conflict",
                    "其他窗口已修改同一指令：" + "、".join(sorted(clashes)),
                    status="conflict",
                    message_key="error.commands.revision_conflict",
                    params={"commands": sorted(clashes)},
                    revision=revision,
                    disabled=sorted(current),
                    conflicts=sorted(clashes),
                )
            disabled = sorted(
                (current - edits.keys()) | {key for key, value in edits.items() if value}
            )
            newly_enabled = ENGINE_REQUIRED_COMMANDS.intersection(current.difference(disabled))
            if newly_enabled and not self._engine_ready():
                return _panel_error(
                    "commands.engine_required",
                    "请先安装独立引擎或设置远程引擎地址，再启用相关指令。",
                    params={"commands": sorted(newly_enabled)},
                    engine_ready=False,
                )
            conf = getattr(self.p, "_config", None)
            if conf is None or not callable(getattr(conf, "save_config", None)):
                return _panel_error(
                    "commands.config_unavailable", "无法取得插件配置，指令开关未保存"
                )
            changes = {"disabled_commands": disabled}
            try:
                if conf.get("disabled_commands") != disabled:
                    _write_config_changes(conf, changes)
            except Exception as exc:  # noqa: BLE001
                logger.warning("指令开关保存失败（%s）", type(exc).__name__)
                return _panel_error("commands.save_failed", "指令开关保存失败，请检查插件配置")
            self._apply_live(changes)
            revision, _ = self._command_snapshot()
        logger.info("面板保存指令开关：关闭 %d 条", len(disabled))
        return {"status": "ok", "disabled": disabled, "revision": revision}
