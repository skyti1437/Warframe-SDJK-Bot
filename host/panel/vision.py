"""识图渠道的选择、测试与调用预算。"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import os
import re
import uuid
from pathlib import Path

from .operations import _PanelClosed
from .runtime import _prov_id, public_error_text, riven_read_selection


def _png_data_url(size: int = 32) -> str:
    """纯色方图 PNG（data URL），不含任何用户数据。

    ★ 2026-10-16 线上：1×1 图被 qwen-vl-ocr 以「宽高须 >10」400 拒绝 ⇒ 用 32×32。
    """
    import base64
    import struct
    import zlib

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    raw = b"".join(b"\x00" + b"\xff\xff\xff" * size for _ in range(size))
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
    return "data:image/png;base64," + base64.b64encode(png).decode()


_PING_PNG = _png_data_url(32)

_LIVE_MAX_TRIES = 3  # 面板最多调用渠道 text_chat 的次数；不统计 SDK 内部 HTTP 重试

_VISION_ROUTES = {
    "compat": ("vision_provider_id", "_vision_providers"),
    "riven": ("vision_provider_id_riven", "_riven_vision_providers"),
    "line": ("vision_provider_id_line", "_line_vision_providers"),
    "scan": ("vision_provider_id_scan", "_scan_vision_providers"),
    "scan_equipment": ("vision_provider_id_scan_equipment", "_scan_equipment_providers"),
    "line_recheck": ("vision_provider_id_line_recheck", "_line_recheck_vision_providers"),
}

_VISION_CALL_AUDIT = {
    "attempted_unit": "provider_text_chat_call",
    "sent_semantics": "provider_method_invoked",
    "actual_http_requests": 0,
    "notice": "attempted 仅统计渠道 text_chat 方法调用，sent 仅表示已尝试调用该方法；"
    "不统计 SDK 内部重试，不代表实际 HTTP 请求次数或费用硬上限。调用后实际 HTTP 次数未知。",
}

_RIVEN_SWITCH_ROUTES = (
    "vision_provider_id_riven",
    "vision_provider_id_line",
    "vision_provider_id_line_recheck",
    "vision_provider_id",
)


class _VisionRouteProbe:
    """在只读代理上执行真实 selector，并记录实际查找分支，不改宿主方法。

    嵌套 selector 仍绑定此代理；配置与渠道访问委托宿主。因此窄读是否回落取决于
    本次查找结果，而不是比较渠道 ID 或对象身份（同 ID 可对应不同对象）。
    """

    def __init__(self, host, cfg=None):
        self.host = host
        self.lookups = []
        self._quiet_vision_routes = True
        if isinstance(host, _VisionRouteProbe):
            self._vision_inventory = host._vision_inventory
        else:
            enumerate_providers = getattr(getattr(host, "context", None), "get_all_providers", None)
            self._vision_inventory = None
            if enumerate_providers is not None:
                try:
                    providers = enumerate_providers() or []
                    inventory = {_prov_id(p): p for p in providers}
                    # 宿主允许多个配置 ID 指向同一实例，模型显示名不能代替配置 ID。
                    registered = getattr(
                        getattr(host.context, "provider_manager", None), "inst_map", {}
                    )
                    instances = {id(p) for p in providers}
                    inventory.update(
                        (key, p) for key, p in registered.items() if id(p) in instances
                    )
                    self._vision_inventory = inventory
                except Exception:  # noqa: BLE001 - 只读探测失败时不逐个猜测渠道
                    self._vision_inventory = {}
        if cfg is not None:
            self.cfg = cfg

    def __getattr__(self, name):
        value = getattr(self.host, name)
        if name in {entry[1] for entry in _VISION_ROUTES.values()} | {
            "_cfg_str",
            "_vision_routes_isolated",
            "_vision_route_value",
        }:
            func = getattr(value, "__func__", None)
            if func is not None:
                return func.__get__(self)
        return value

    def _try_get_provider(self, pid):
        known = self._vision_inventory is None or pid in self._vision_inventory
        provider = self.host._try_get_provider(pid) if known else None
        self.lookups.append((pid, bool(provider)))
        return provider


class VisionRoutes:
    _pid = staticmethod(_prov_id)

    def _test_vision_resolve(self) -> dict:
        """只解析渠道，不调模型（零成本）。"""
        try:
            probe = _VisionRouteProbe(self.p)
            main = [self._pid(p) for p in probe._vision_providers()]
            line = [self._pid(p) for p in probe._line_vision_providers()]
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "code": "connection.vision_resolve_failed",
                "params": {"error_type": type(exc).__name__},
                "detail": f"解析渠道异常：{self._vision_failure(exc)}",
            }
        if not main:
            return {
                "ok": False,
                "code": "connection.vision_unavailable",
                "params": {"field": "vision_provider_id"},
                "detail": "没有可用的多模态渠道：请在配置 vision_provider_id 填一个",
            }
        return {
            "ok": True,
            "code": "connection.vision_resolved" if line else "connection.vision_inherited",
            "params": {"main": main, "line": line},
            "detail": f"兼容主渠道（按优先级）：{'、'.join(main)}；紫卡窄读：{'、'.join(line) or '同主渠道'}",
        }

    def _resolve_vision_route(self, route: str, *, host=None) -> tuple[dict, list]:
        """解析与真调共用真实 selector；返回公开元数据及不对外序列化的渠道对象。"""
        host = self.p if host is None else host
        key, selector = _VISION_ROUTES[route]
        cfg = getattr(host, "_cfg_str", None)
        configured = cfg(key) if callable(cfg) else ""
        probe = _VisionRouteProbe(host)
        try:
            invalid_type = not isinstance(getattr(host, "cfg", {}).get(key, ""), str)
        except Exception:  # noqa: BLE001
            invalid_type = True
        error = "渠道配置类型异常" if invalid_type else ""
        try:
            providers = [p for p in getattr(probe, selector)() if p is not None]
        except Exception as exc:  # noqa: BLE001
            providers = []
            error = f"解析渠道异常：{type(exc).__name__}"
        isolated = bool(getattr(host, "_vision_routes_isolated", lambda: False)())
        fallback = False
        inherited_from = None
        if route == "line" and configured:
            # 真实 _line_vision_providers 的第一次查找就是显式窄读渠道。
            # 不用输出 ID 猜：显式选中与主读同一对象，也仍是显式配置。
            lookup = next((ok for pid, ok in probe.lookups if pid == configured), None)
            if lookup is False and isolated:
                source_mode = "explicit_unavailable"
            elif lookup is False:
                source_mode, inherited_from, fallback = "fallback_riven", "riven", True
            elif lookup is True:
                source_mode = "explicit"
            else:
                source_mode = "unknown"  # 自定义 selector 不暴露查找分支时不臆断
        elif configured:
            source_mode = "explicit" if providers else "explicit_unavailable"
        elif isolated and route in ("riven", "scan"):
            source_mode = "unconfigured"
        elif route == "line_recheck":
            source_mode = "disabled"
        elif route == "compat":
            source_mode = "automatic"
        else:
            inherited_from = {"line": "riven", "scan_equipment": "scan"}.get(route, "compat")
            source_mode = f"inherit_{inherited_from}"
        cap = {
            "compat": None,
            "riven": 1,
            "line": 1,
            "scan": 4,
            "scan_equipment": 1,
            "line_recheck": 1,
        }[route]
        selected = providers if cap is None else providers[:cap]
        live_limit = min(_LIVE_MAX_TRIES, len(selected))
        limits = {
            "runtime_provider_cap": cap,
            "runtime_selected_count": len(selected),
            "live_max_tries": live_limit,
            "live_provider_call_cap": _LIVE_MAX_TRIES,
            "live_count_unit": "provider_text_chat_call",
        }
        if route == "scan":
            limits.update(
                focus_provider_cap=1,
                focus_selected_count=min(1, len(providers)),
                title_provider_cap=2,
                title_selected_count=min(2, len(providers)),
                legacy_damage_rows_provider_cap=2,
                legacy_damage_rows_active=False,
            )
        info = {
            "route": route,
            "isolated": isolated,
            "config_key": key,
            "configured_id": public_error_text(configured)
            if configured and not invalid_type
            else "",
            "source_mode": source_mode,
            "inherited_from": inherited_from,
            "fallback": fallback,
            "available": bool(selected),
            "provider_ids": [public_error_text(self._pid(p)) for p in providers],
            "selected_provider_ids": [public_error_text(self._pid(p)) for p in selected],
            "limits": limits,
            "error": error,
        }
        return info, selected

    def _riven_effective_snapshot(self, cfg: dict, local, status) -> dict:
        """仅白名单派生模式与修订；不公开本地配置、路径、凭据或异常原文。"""
        flag = cfg.get("riven_single_ocr")
        fallback_flag = cfg.get("riven_local_cloud_fallback")
        isolated_flag = cfg.get("vision_routes_isolated", False)
        isolated = isolated_flag if type(isolated_flag) is bool else True
        basis = {
            "local_manager": local is not None,
            "local_state": "absent" if local is None else "unavailable",
            "local_revision": None,
            "single_ocr": flag is True,
            "local_fallback": fallback_flag is True,
            "isolated": isolated,
        }
        result = {
            "mode": "unknown",
            "revision": "",
            "basis": basis,
            "blocked": True,
            "reason": "本地状态暂不可读，请刷新确认",
            "reason_code": "local_unreadable",
        }
        if local is not None:
            if not isinstance(status, dict):
                return result
            revision = status.get("revision")
            if type(revision) is int and revision >= 0:
                basis["local_revision"] = revision
            if status.get("ok") is not True:
                basis["local_state"] = "invalid"
            elif type(status.get("enabled")) is bool:
                basis["local_state"] = "enabled" if status["enabled"] else "disabled"
            else:
                basis["local_state"] = "invalid"
                result.update(
                    reason="本地状态字段异常，请检查本地配置", reason_code="local_invalid"
                )
                return result
        mode = (
            riven_read_selection(flag, status, fallback_flag)
            if local is not None
            else riven_read_selection(flag)
        )
        cloud_mode = ("single" if flag is True else "dual") if mode == "local_fallback" else mode
        result.update(
            mode=mode,
            blocked=False,
            reason_code="local_fallback_selected" if mode == "local_fallback" else "selected",
            reason={
                "local": "已选择本地 OCR",
                "local_fallback": "先使用本地 OCR，拒收后按已保存的云端偏好读取",
                "single": "已选择单模型 OCR",
                "dual": "已选择双路模型",
            }[mode],
        )
        if basis["local_state"] == "invalid":
            reason = (
                "本地配置异常，按运行入口停止云端回落"
                if status.get("ok") is not True
                else "本地状态字段异常，请检查本地配置"
            )
            result.update(
                blocked=True,
                reason=reason,
                reason_code="local_config_invalid"
                if status.get("ok") is not True
                else "local_invalid",
            )
        elif mode in {"local", "local_fallback"} and (
            status.get("closed") is True
            or status.get("models_found") is False
            or status.get("implemented") is False
            or ("check_ok" in status and status["check_ok"] is not True)
            or (
                "python" in status
                and (
                    not isinstance(status["python"], str)
                    or not Path(status["python"]).is_file()
                    or not os.access(status["python"], os.X_OK)
                )
            )
        ):
            result.update(
                blocked=True,
                reason="本地 OCR 暂不可用，请检查本地配置",
                reason_code="local_unavailable",
            )
        if mode != "local" and (
            type(isolated_flag) is not bool or (flag is not None and type(flag) is not bool)
        ):
            result.update(
                mode="unknown",
                revision="",
                blocked=True,
                reason="读取方式配置异常，请检查已保存配置",
                reason_code="mode_config_invalid",
            )
            return result
        # 渠道 ID 只作为哈希输入；不把 endpoint、key、路径或整个配置放进修订。
        if cloud_mode == "single" and not isinstance(cfg.get("vision_provider_id_riven", ""), str):
            result.update(
                blocked=True,
                reason="读取方式配置异常，请检查已保存配置",
                reason_code="mode_config_invalid",
            )
        material = {
            "mode": mode,
            "cloud_mode": cloud_mode if cloud_mode != "local" else None,
            "basis": basis,
            "routes": {key: cfg.get(key, "") for key in _RIVEN_SWITCH_ROUTES},
        }
        # 非字符串路由只记录类型，避免将异常嵌套配置中的凭据纳入哈希。
        material["routes"] = {
            key: value if isinstance(value, str) else {"invalid": type(value).__name__}
            for key, value in material["routes"].items()
        }
        result["revision"] = hashlib.sha256(
            json.dumps(material, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        return result

    @staticmethod
    def _riven_single_available(frozen):
        pid = frozen._vision_route_value("vision_provider_id_riven")
        selected = frozen._try_get_provider(pid) if pid else None
        client = getattr(selected, "client", None)
        completions = getattr(getattr(client, "chat", None), "completions", None)
        return all(
            callable(method)
            for method in (
                getattr(selected, "get_model", None),
                getattr(client, "with_options", None),
                getattr(completions, "create", None),
            )
        )

    def _test_vision_routes(self) -> dict:
        """同一次本地状态与配置快照诊断；不识别、不调用模型、不启动 worker。"""
        try:
            before = copy.deepcopy(dict(getattr(self.p, "cfg", {}) or {}))
        except Exception:  # noqa: BLE001
            before = None
        local = getattr(self.p, "local_ocr", None)
        status = None
        if local is not None:
            try:
                status = copy.deepcopy(local.status())
            except Exception:  # noqa: BLE001 - 未知状态绝不猜测云端
                pass
        frozen = _VisionRouteProbe(self.p, cfg=before or {})
        effective = self._riven_effective_snapshot(before or {}, local, status)
        routes = (
            [self._resolve_vision_route(route, host=frozen)[0] for route in _VISION_ROUTES]
            if before is not None
            else []
        )
        mode = effective["mode"]
        fallback = mode == "local_fallback"
        single = mode == "single" or (fallback and effective["basis"]["single_ocr"])
        if effective["mode"] in {"local", "unknown"}:
            for row in routes:
                if row["route"] in {"riven", "line", "line_recheck"}:
                    row["runtime_active"] = False
        if single:
            for row in routes:
                if row["route"] in {"line", "line_recheck"}:
                    row["runtime_active"] = False
                if row["route"] == "riven":
                    row["available"] = self._riven_single_available(frozen)
                    if not row["available"]:
                        row["error"] = "请指定兼容图像对话接口的紫卡主读渠道"
        if mode in {"single", "dual", "local_fallback"} and not effective["blocked"]:
            active = {"riven"} if single else {"riven", "line"}
            if not any(row["available"] for row in routes if row["route"] in active):
                effective.update(
                    blocked=True,
                    reason=(
                        "仍先使用本地 OCR，云端兜底渠道暂不可用"
                        if fallback
                        else "已选模式的渠道不可用，请检查渠道配置"
                    ),
                    reason_code="fallback_channel_unavailable"
                    if fallback
                    else "channel_unavailable",
                )
        try:
            changed = before is None or before != dict(getattr(self.p, "cfg", {}) or {})
        except Exception:  # noqa: BLE001
            changed = True
        if changed or local is not getattr(self.p, "local_ocr", None) or self.closed:
            effective.update(
                mode="unknown",
                revision="",
                blocked=True,
                reason="配置正在变化或服务已停用，请刷新确认",
                reason_code="snapshot_changed",
            )
            for row in routes:
                if row["route"] in {"riven", "line", "line_recheck"}:
                    row["runtime_active"] = False
        detail = {
            "local": "紫卡使用本地 OCR，云端读取不参与。",
            "local_fallback": (
                "紫卡先用本地 OCR，拒收后使用单模型兜底。"
                if single
                else "紫卡先用本地 OCR，拒收后使用双路模型兜底。"
            ),
            "single": "紫卡使用单个主读 OCR 渠道。首读原图，必要时用同一渠道复读增强图和位置。",
            "dual": "紫卡主读与窄读分别判断可用性，各取首个渠道。",
            "unknown": "紫卡实际读取方式暂不可确认，请刷新。",
        }[effective["mode"]]
        return {
            "riven_read_mode": {
                "single": "single_ocr",
                "local_fallback": "local_fallback",
            }.get(effective["mode"], "configured_routes"),
            "riven_effective_mode": effective,
            "ok": all(row["available"] for row in routes if row.get("runtime_active", True)),
            "detail": detail
            + "识卡主读最多4路，标题补读最多2路，装备文字可独立选1路，其它分区按需执行。",
            "routes": routes,
            "attempted": 0,
            **_VISION_CALL_AUDIT,
            "sent": False,
            "not_sent_reason": "resolve_only",
        }

    @staticmethod
    def _vision_failure(exc: Exception) -> str:
        """不把 SDK 的 key、请求头、endpoint 或响应体原文发回页面。"""
        code = re.search(r"\b[45]\d{2}\b", str(exc))
        return f"{type(exc).__name__}" + (f"（HTTP {code[0]}）" if code else "")

    def _reserve_panel_vision_call(self, provider) -> bool:
        return self.p.reserve_vision_provider_budget(self.p.vision_provider_budget_key(provider))

    async def _test_vision_live(self, route: str = "compat") -> dict:
        """只测选定任务渠道的连通性；逐个发送、成功即停，不执行识别竞速。"""
        if not isinstance(route, str) or route not in _VISION_ROUTES:
            return {
                "ok": False,
                "route": route,
                "detail": "未知视觉任务",
                "attempted": 0,
                **_VISION_CALL_AUDIT,
                "sent": False,
                "not_sent_reason": "invalid_route",
            }
        info, provs = self._resolve_vision_route(route)
        results = []
        audit = {
            "route": route,
            "route_info": info,
            "attempted": 0,
            **_VISION_CALL_AUDIT,
            "sent": False,
            "attempts": results,
            "test_mode": "sequential_connectivity",
            "notice": "仅按顺序逐个做连通性测试、成功即停；不执行截图识别或识别竞速。"
            + _VISION_CALL_AUDIT["notice"],
            "not_sent_provider_ids": list(info["selected_provider_ids"]),
            "not_sent_reason": "no_candidates",
        }
        if not provs:
            return {"ok": False, "detail": info["error"] or "没有可用的多模态渠道", **audit}
        tries = []
        for prov in provs[: info["limits"]["live_max_tries"]]:
            # 停用或等待锁期间停用后，下一路尚未发送的请求也要拒绝。
            if self._gone() is not None:
                audit["not_sent_reason"] = "panel_closed"
                return {"ok": False, "detail": "面板已停用，未继续发送", **audit}
            pid = public_error_text(self._pid(prov))
            if not self._reserve_panel_vision_call(prov):
                audit["not_sent_reason"] = "provider_budget"
                return {"ok": False, "detail": "渠道账号调用额度已用完", **audit}
            audit["attempted"] += 1
            audit["not_sent_provider_ids"] = info["selected_provider_ids"][audit["attempted"] :]
            audit["sent"] = True
            audit["actual_http_requests"] = None
            audit["not_sent_reason"] = ""
            attempt = {"provider_id": pid, "status": "started"}
            results.append(attempt)
            try:
                resp = await self._wait_for_operation(
                    prov.text_chat(
                        prompt="这是连通性测试，请只回复 OK",
                        session_id=f"sdjk-ping-{uuid.uuid4().hex[:8]}",
                        image_urls=[_PING_PNG],
                    ),
                    30,
                )
            except _PanelClosed:
                attempt["status"] = "cancelled"
                audit["not_sent_reason"] = "panel_closed"
                return {"ok": False, "detail": "面板已停用，未继续发送", **audit}
            except asyncio.TimeoutError:
                attempt["status"] = "timeout"
                tries.append(f"{pid} 30 秒无响应")
                continue
            except Exception as exc:  # noqa: BLE001
                attempt["status"] = "error"
                attempt["error"] = self._vision_failure(exc)
                tries.append(f"{pid} 失败：{attempt['error']}")
                continue
            text = str(getattr(resp, "completion_text", "") or "").strip()
            if text:
                attempt["status"] = "ok"
                if audit["not_sent_provider_ids"]:
                    audit["not_sent_reason"] = "success_stop"
                # 仅显示固定测试期望值；其它非空内容不回显，避免模型/代理返回敏感配置。
                reply = "OK" if text.upper() == "OK" else "已收到非空响应"
                head = f"{pid} 回复：{reply}"
                return {
                    "ok": True,
                    "detail": "；".join([head, *(f"先试 {t}" for t in tries)]),
                    **audit,
                }
            attempt["status"] = "empty"
            tries.append(f"{pid} 返回空")
        if audit["not_sent_provider_ids"]:
            audit["not_sent_reason"] = "budget_limit"
        return {"ok": False, "detail": "；".join(tries)[:600], **audit}
