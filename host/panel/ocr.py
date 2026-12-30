"""识别模式、安装状态与本地试识别。"""

from __future__ import annotations

import copy
import os
import re
from contextlib import nullcontext
from pathlib import Path

from .operations import _PanelClosed, _panel_diagnostic, _panel_error
from .runtime import OCRConflict, decode_image_data_url
from .vision import _RIVEN_SWITCH_ROUTES, _VisionRouteProbe


class OCRRoutes:
    # ---- 路由 ----
    def _ocr_service(self):
        if self.closed:
            return None
        return getattr(self.p, "local_ocr", None)

    @staticmethod
    def _ocr_unavailable():
        return _panel_error(
            "unavailable",
            "本地 OCR 服务不可用或正在重载",
            status=None,
            message_key="error.ocr.unavailable",
            ok=False,
            implemented=False,
        )

    async def riven_ocr_status(self):
        service = self._ocr_service()
        if service is None:
            return self._ocr_unavailable()
        status = service.status()
        return {**status, **self._managed_ocr_state(status)}

    def _managed_ocr_state(self, status):
        installer = getattr(self.p, "local_ocr_installer", None)
        if installer is None:
            return {"managed": False, "installed_ready": False}
        return installer.readiness(status)

    async def _ocr_action(self, action):
        service = self._ocr_service()
        if service is None:
            return self._ocr_unavailable()
        body = await self._body()
        if self.closed:
            return self._ocr_unavailable()
        try:
            if action == "save" and body.get("check") is not True:
                return await service.save(body)
            if action in ("check", "save"):
                if self._ocr_check_lock.locked():
                    return _panel_error(
                        "ocr.busy", "本地 OCR 正忙，请稍后重试", status=None, ok=False
                    )
                async with self._ocr_check_lock:
                    result = await self._wait_for_operation(
                        service.save_and_check(body)
                        if action == "save"
                        else service.check(
                            body.get("engine"), body.get("python"), body.get("model_dir")
                        )
                    )
                if result.get("code") in ("ocr.check_io", "ocr.check_failed"):
                    result = {**result, "message": "本地 OCR 检查失败，请核对配置和环境"}
                # check 是已完成的检查请求；check_ok 表达检查结论，不用HTTP错误吞掉详情。
                return {
                    **result,
                    "ok": True,
                    "check_ok": result.get("ok") is True,
                    "findings": [str(result.get("message") or "检查完成")],
                    "finding_receipts": [
                        {
                            "code": result.get("code", "ocr.checked"),
                            "params": result.get("params", {}),
                        }
                    ],
                }
            if body.get("enabled") is True:
                state = self._managed_ocr_state(service.status())
                if state["managed"] and not state["installed_ready"]:
                    return _panel_error(
                        "ocr.check_failed", "本地 OCR 环境需要重新检查", status=None, ok=False
                    )
            return await service.enable(body.get("enabled"), body.get("revision"))
        except _PanelClosed:
            return self._ocr_unavailable()
        except OCRConflict:
            return _panel_error(
                "revision_conflict",
                "本地 OCR 配置修订号已变化，请重新读取",
                status=None,
                message_key="error.ocr.revision_conflict",
                ok=False,
            )
        except (ValueError, OSError) as exc:
            return _panel_error(
                "invalid_config",
                "本地 OCR 配置无效，请检查设置",
                status=None,
                message_key="error.ocr.invalid_config",
                diagnostic=_panel_diagnostic(exc),
                ok=False,
            )

    async def riven_ocr_check(self):
        return await self._ocr_action("check")

    async def riven_ocr_save(self):
        return await self._ocr_action("save")

    async def riven_ocr_enable(self):
        return await self._ocr_action("enable")

    async def riven_mode_switch(self):
        body = await self._body()
        if self.closed:
            return self._riven_switch_error("closed", "插件已停用或正在重载，请刷新页面")
        mode, revision = body.get("mode"), body.get("revision")
        if mode not in ("local", "local_fallback", "single", "dual"):
            return self._riven_switch_error("invalid_mode", "请选择有效的紫卡读取方式")
        if body.get("confirmed") is not True:
            return self._riven_switch_error("confirmation_required", "请确认切换紫卡读取方式")
        if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{64}", revision):
            return self._riven_switch_error("invalid_revision", "请先刷新并确认当前读取方式")
        if (
            self._save_lock.locked()
            or self._test_lock.locked()
            or getattr(self.p, "_ocr_busy", None)
        ):
            return self._riven_switch_error("busy", "设置正在保存或识图正在进行，请稍后重试")
        async with self._save_lock:
            local = getattr(self.p, "local_ocr", None)
            try:
                with local._locked() if local is not None else nullcontext():
                    return self._commit_riven_mode(mode, revision, local)
            except Exception:  # noqa: BLE001 - 不公开配置、渠道或文件路径的异常细节
                return self._riven_switch_error("invalid_config", "读取配置失败，请检查后重试")

    @staticmethod
    def _riven_switch_error(code, message):
        return _panel_error(
            code, message, status=None, message_key=f"error.riven_mode.{code}", ok=False
        )

    def _commit_riven_mode(self, mode, revision, local):
        error = self._riven_switch_error
        if self.closed:
            return error("closed", "插件已停用或正在重载，请刷新页面")
        running = getattr(self.p, "cfg", None)
        if not isinstance(running, dict):
            return error("invalid_config", "插件运行配置不可用")
        cfg = copy.deepcopy(running)
        status = local.status() if local is not None else None
        snapshot = self._riven_effective_snapshot(cfg, local, status)
        if snapshot["revision"] != revision:
            return error("revision_conflict", "读取方式或渠道配置已变化，请刷新后重新确认")
        if local is not None:
            if status.get("ok") is not True:
                return error("invalid_config", "请先修复本地 OCR 配置")
            if status.get("closed"):
                return error("closed", "本地 OCR 管理器已关闭，请刷新页面")
            if local._switch_busy():
                return error("busy", "本地 OCR 正在使用，请稍后重试")
        enable_local = mode in {"local", "local_fallback"}
        if enable_local:
            if local is None:
                return error("local_unavailable", "本地 OCR 管理器不可用")
            try:
                local._check_enable(status)
            except ValueError:
                return error("local_unavailable", "请先保存本地 OCR 配置并检查通过")
            readiness = self._managed_ocr_state(status)
            if readiness["managed"] and not readiness["installed_ready"]:
                return error("local_unavailable", "请重新检查受管 OCR 环境")
            python = Path(status["python"])
            if not python.is_file() or not os.access(python, os.X_OK):
                return error("local_unavailable", "本地 OCR 解释器不存在或不可执行")
            if status.get("models_found") is not True:
                return error("local_unavailable", "本地 OCR 模型文件不齐，请检查模型目录")
        if mode != "local":
            if type(cfg.get("vision_routes_isolated", False)) is not bool:
                return error("invalid_config", "视觉路由隔离状态异常，请检查已保存配置")
            if mode == "local_fallback" and type(cfg.get("riven_single_ocr", False)) is not bool:
                return error("invalid_config", "云端读取偏好异常，请检查已保存配置")
            single = mode == "single" or (
                mode == "local_fallback" and cfg.get("riven_single_ocr") is True
            )
            frozen = _VisionRouteProbe(self.p, cfg=cfg)
            available = (
                self._riven_single_available(frozen)
                if single
                else any(
                    self._resolve_vision_route(route, host=frozen)[0]["available"]
                    for route in ("riven", "line")
                )
            )
            if not available:
                return error("route_unavailable", "目标读取方式没有可用渠道，请检查渠道配置")
        if self.closed:
            return error("closed", "插件已停用或正在重载，请刷新页面")
        if (
            running is not self.p.cfg
            or running != cfg
            or local is not getattr(self.p, "local_ocr", None)
        ):
            return error("revision_conflict", "读取方式或渠道配置已变化，请刷新后重新确认")
        change_local = local is not None and status["enabled"] != enable_local
        data = None
        if change_local:
            data = local._read()
            try:
                local._cas(data, status["revision"])
            except OCRConflict:
                return error("revision_conflict", "本地 OCR 配置已变化，请刷新后重新确认")
        clean = {"riven_local_cloud_fallback": mode == "local_fallback"}
        if not enable_local:
            clean["riven_single_ocr"] = mode == "single"
        conf = getattr(self.p, "_config", None)
        if conf is None or not callable(getattr(conf, "save_config", None)):
            return error("invalid_config", "插件持久配置不可用")
        defaults = dict.fromkeys(_RIVEN_SWITCH_ROUTES, "")
        defaults.update(
            vision_routes_isolated=False, riven_single_ocr=False, riven_local_cloud_fallback=False
        )
        for key, default in defaults.items():
            saved, live = conf.get(key, default), cfg.get(key, default)
            if type(saved) is not type(live) or saved != live:
                return error("revision_conflict", "已保存配置与运行配置不一致，请刷新后重新确认")
        previous = {key: conf[key] for key in clean if key in conf}
        persisted = clean != previous
        try:
            if persisted:
                conf.update(clean)
                conf.save_config()
            if change_local:
                local._write_enabled(data, enable_local)
        except Exception:  # noqa: BLE001 - 在释放 OCR 锁前恢复宿主配置
            if persisted:
                for key in clean:
                    if key in previous:
                        conf[key] = previous[key]
                    else:
                        conf.pop(key, None)
                try:
                    conf.save_config()
                except Exception:  # noqa: BLE001
                    return error("rollback_failed", "切换失败且持久配置恢复失败，请检查已保存配置")
            return error("save_failed", "切换保存失败，原有读取方式保留")
        self._apply_live(clean)
        self._migration_previews.clear()
        return {"ok": True, "mode": mode}

    async def riven_ocr_try(self):
        service = self._ocr_service()
        if service is None:
            return self._ocr_unavailable()
        body = await self._body()
        if self.closed:
            return self._ocr_unavailable()
        if body.get("confirmed") is not True:
            return _panel_error(
                "confirmation_required",
                "请确认执行一次本地识别",
                status=None,
                message_key="error.ocr.confirmation_required",
                ok=False,
            )
        revision = body.get("revision")
        if type(revision) is not int or not 0 <= revision <= 2**53 - 1:
            return _panel_error(
                "invalid_revision",
                "请重新读取本地 OCR 配置，并携带有效修订号确认试识别",
                status=None,
                message_key="error.ocr.invalid_revision",
                ok=False,
            )
        try:
            image = decode_image_data_url(body.get("image_data_url"))
        except ValueError as exc:
            return _panel_error(
                "invalid_image",
                str(exc),
                status=None,
                message_key="error.ocr.invalid_image",
                ok=False,
            )
        try:
            result = await self._wait_for_operation(
                service.recognize(image, expected_revision=revision)
            )
        except _PanelClosed:
            return self._ocr_unavailable()
        if result.get("state") == "worker_error":
            return _panel_error(
                "ocr.worker_error",
                "本地 OCR 识别失败，请检查环境与模型",
                status="local_error",
                ok=False,
                state="worker_error",
                configuration_revision=result.get("configuration_revision"),
            )
        return result

    async def riven_ocr_install_status(self):
        installer = getattr(self.p, "local_ocr_installer", None) if not self.closed else None
        service = self._ocr_service()
        if installer is None or service is None:
            return self._ocr_unavailable()
        return {
            **installer.status(),
            "supported": installer._supported(),
            **installer.readiness(service.status()),
        }

    async def riven_ocr_install(self):
        installer = getattr(self.p, "local_ocr_installer", None) if not self.closed else None
        service = self._ocr_service()
        if installer is None or service is None:
            return self._ocr_unavailable()
        body = await self._body()
        if self.closed:
            return self._ocr_unavailable()
        return await installer.start(
            body.get("confirmed") is True,
            expected_job_id=body.get("job_id"),
            service=service,
            revision=body.get("revision"),
            force=body.get("force") is True,
        )
