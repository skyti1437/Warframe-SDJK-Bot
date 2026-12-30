"""渠道迁移预览、确认与过期清理。"""

from __future__ import annotations

import hashlib
import json
import uuid

from .operations import _panel_diagnostic, _panel_error
from .preferences import PLATFORM_LABELS
from .runtime import logger


_MIGRATION_TTL = 180


class MigrationRoutes:
    def _enabled_platforms(self) -> list[str]:
        """AstrBot 里已加载的聊天平台类型（去重、按 PLATFORM_LABELS 顺序；读不到时返回空）。"""
        try:
            insts = self.p.context.platform_manager.get_insts() or []
        except Exception:  # noqa: BLE001 - 旧宿主或测试桩没有 platform_manager
            return []
        names = set()
        for inst in insts:
            try:
                names.add(str(inst.meta().name))
            except Exception:  # noqa: BLE001
                continue
        return [k for k in PLATFORM_LABELS if k in names]

    def _migration_plan(self, operation="migrate"):
        if operation not in ("migrate", "rollback"):
            raise ValueError("未知迁移动作")
        conf = getattr(self.p, "_config", None)
        if conf is None or not hasattr(conf, "save_config"):
            raise ValueError("拿不到插件配置对象")
        keys = (
            "vision_provider_id",
            "vision_provider_id_riven",
            "vision_provider_id_line",
            "vision_provider_id_scan",
        )
        values = {key: conf.get(key, "") for key in keys}
        if any(not isinstance(value, str) for value in values.values()):
            raise ValueError("渠道配置格式异常，请先检查配置")
        flag = conf.get("vision_routes_isolated", False)
        if type(flag) is not bool:
            raise ValueError("隔离状态格式异常，请先检查配置")
        cfg = getattr(self.p, "cfg", {})
        if (
            any(cfg.get(key, "") != value for key, value in values.items())
            or cfg.get("vision_routes_isolated", False) != flag
        ):
            raise ValueError("运行配置与持久配置不一致，请刷新或重载后再迁移")
        target = {key: value.strip() for key, value in values.items()}
        clean = {}
        if operation == "migrate":
            for key in ("vision_provider_id_riven", "vision_provider_id_scan"):
                if not target[key] and target["vision_provider_id"]:
                    target[key] = target["vision_provider_id"]
                    clean[key] = target[key]
            if not target["vision_provider_id_line"] and target["vision_provider_id_riven"]:
                target["vision_provider_id_line"] = target["vision_provider_id_riven"]
                clean["vision_provider_id_line"] = target["vision_provider_id_line"]
        available = {}
        registered = getattr(
            getattr(getattr(self.p, "context", None), "provider_manager", None), "inst_map", None
        )
        resolve = (
            registered.get
            if isinstance(registered, dict)
            else getattr(self.p, "_try_get_provider", None)
        )
        for key in keys[1:]:
            try:
                available[key] = bool(target[key] and callable(resolve) and resolve(target[key]))
            except Exception:  # noqa: BLE001 - 渠道解析失败只阻止迁移，不进行外呼
                available[key] = False
        blocked = [key for key in keys[1:] if not available[key]] if operation == "migrate" else []
        already = flag if operation == "migrate" else not flag
        if already:
            clean = {}
        elif not blocked:
            clean["vision_routes_isolated"] = operation == "migrate"
        snapshot = {
            "values": values,
            "flag": flag,
            "operation": operation,
            "available": available,
            "changes": clean,
        }
        revision = hashlib.sha256(
            json.dumps(snapshot, ensure_ascii=False, sort_keys=True).encode()
        ).hexdigest()
        return {
            "ok": True,
            "operation": operation,
            "isolated": flag,
            "phase": "isolated" if flag else "legacy_pending",
            "revision": revision,
            "changes": clean,
            "current": values,
            "available": available,
            "requires_selection": blocked,
            "can_apply": not already and not blocked,
            "already_applied": already,
            "legacy_retained": True,
            "attempted": 0,
            "sent": False,
            "message": "旧兼容值保留；只复制留空的专用项，不猜测自动枚举的渠道。迁移后专用项留空就停止该任务。机器总并发预算仍共享。",
        }

    async def vision_migration_status(self):
        if self.closed:
            return _panel_error(
                "closed", status=None, message_key="error.migration.closed", ok=False
            )
        try:
            return self._migration_plan()
        except (ValueError, OSError) as exc:
            return _panel_error(
                "invalid_config",
                str(exc),
                status=None,
                message_key="error.migration.invalid_config",
                diagnostic=_panel_diagnostic(exc),
                ok=False,
            )

    async def vision_migration_prepare(self):
        if self.closed:
            return _panel_error(
                "closed", status=None, message_key="error.migration.closed", ok=False
            )
        body = await self._body()
        if self.closed:
            return _panel_error(
                "closed", status=None, message_key="error.migration.closed", ok=False
            )
        try:
            plan = self._migration_plan(body.get("operation", "migrate"))
        except (ValueError, OSError) as exc:
            return _panel_error(
                "invalid_config",
                str(exc),
                status=None,
                message_key="error.migration.invalid_config",
                diagnostic=_panel_diagnostic(exc),
                ok=False,
            )
        if not plan["can_apply"]:
            return {
                **plan,
                "code": "already_applied" if plan["already_applied"] else "selection_required",
            }
        now = self._monotonic()
        self._expire_caches()
        if len(self._migration_previews) >= 4:
            return _panel_error(
                "busy",
                "待确认迁移过多，请稍后重新预览",
                status=None,
                message_key="error.migration.limit",
                ok=False,
            )
        token = uuid.uuid4().hex
        self._migration_previews[token] = {"plan": plan, "expires": now + _MIGRATION_TTL}
        self._expire_caches()
        return {**plan, "token": token, "expires_in": _MIGRATION_TTL}

    async def vision_migration_release(self):
        """幂等释放指定预览；不读写配置，也不影响其它窗口。"""
        if self.closed:
            return _panel_error(
                "closed", status=None, message_key="error.migration.closed", ok=False
            )
        body = await self._body()
        if self.closed:
            return _panel_error(
                "closed", status=None, message_key="error.migration.closed", ok=False
            )
        token = body.get("token")
        if not isinstance(token, str):
            return _panel_error(
                "token_unavailable",
                status=None,
                message_key="error.migration.token_unavailable",
                ok=False,
            )
        released = self._migration_previews.pop(token, None) is not None
        return {"ok": True, "released": released}

    async def vision_migration_apply(self):
        if self.closed:
            return _panel_error(
                "closed", status=None, message_key="error.migration.closed", ok=False
            )
        body = await self._body()
        if self.closed:
            return _panel_error(
                "closed", status=None, message_key="error.migration.closed", ok=False
            )
        if body.get("confirmed") is not True:
            return _panel_error(
                "confirmation_required",
                status=None,
                message_key="error.migration.confirmation_required",
                ok=False,
            )
        token = body.get("token")
        if not isinstance(token, str):
            return _panel_error(
                "token_unavailable",
                status=None,
                message_key="error.migration.token_unavailable",
                ok=False,
            )
        pending = self._migration_previews.get(token)
        if pending is None or pending["expires"] <= self._monotonic():
            self._migration_previews.pop(token, None)
            return _panel_error(
                "token_unavailable",
                status=None,
                message_key="error.migration.token_unavailable",
                ok=False,
            )
        if (
            self._save_lock.locked()
            or self._test_lock.locked()
            or getattr(self.p, "_ocr_busy", None)
        ):
            return _panel_error(
                "busy",
                "设置正在保存或识图正在进行，请结束后重新确认",
                status=None,
                message_key="error.migration.busy",
                ok=False,
            )
        async with self._save_lock:
            self._migration_previews.pop(token, None)
            expected = pending["plan"]
            try:
                plan = self._migration_plan(expected["operation"])
            except (ValueError, OSError) as exc:
                return _panel_error(
                    "invalid_config",
                    str(exc),
                    status=None,
                    message_key="error.migration.invalid_config",
                    diagnostic=_panel_diagnostic(exc),
                    ok=False,
                )
            if (
                plan["revision"] != expected["revision"]
                or body.get("revision") != expected["revision"]
            ):
                return _panel_error(
                    "revision_conflict",
                    "配置或渠道可用性已变化，请重新预览",
                    status=None,
                    message_key="error.migration.revision_conflict",
                    ok=False,
                )
            if not plan["can_apply"]:
                return _panel_error(
                    "selection_required",
                    status=None,
                    message_key="error.migration.selection_required",
                    ok=False,
                )
            conf = self.p._config
            clean = plan["changes"]
            previous = {key: conf[key] for key in clean if key in conf}
            try:
                conf.update(clean)
                conf.save_config()
            except Exception:  # noqa: BLE001 - 与普通设置保存同口径，仅回滚本次内存键
                for key in clean:
                    if key in previous:
                        conf[key] = previous[key]
                    else:
                        conf.pop(key, None)
                return _panel_error(
                    "save_failed",
                    "配置保存失败，未改变运行状态；请检查持久配置后重新预览",
                    status=None,
                    message_key="error.migration.save_failed",
                    ok=False,
                )
            self._apply_live(clean)
            self._migration_previews.clear()
            logger.info("管理员确认视觉路由%s：%s", plan["operation"], sorted(clean))
            return {
                "ok": True,
                "operation": plan["operation"],
                "isolated": clean["vision_routes_isolated"],
                "saved": sorted(clean),
                "legacy_retained": True,
                "attempted": 0,
                "sent": False,
            }
