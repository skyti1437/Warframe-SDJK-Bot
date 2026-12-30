"""依赖资源、资产包管理与回滚。"""

from __future__ import annotations

import asyncio
import re
import time
from pathlib import Path

from .operations import PLUGIN_ROOT, _PanelClosed, _panel_diagnostic, _panel_error
from .runtime import ASSET_BLOCK, AssetPackError, data_registry, logger


REQUIREMENTS = PLUGIN_ROOT / "requirements.txt"


def _ver_tuple(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:4])


def _satisfies(installed: str, op: str, want: str) -> bool:
    try:
        from packaging.version import Version

        a, b = Version(installed), Version(want)
    except Exception:  # noqa: BLE001 - 没有 packaging 时退化为数字元组比较
        a, b = _ver_tuple(installed), _ver_tuple(want)
    return {
        ">=": a >= b,
        ">": a > b,
        "==": a == b,
        "<=": a <= b,
        "<": a < b,
        "!=": a != b,
        "~=": a >= b,
    }.get(op, True)


def deps_status(req_path: Path = REQUIREMENTS) -> list[dict]:
    """requirements.txt 里每个包：要求 / 已装版本 / 是否满足。"""
    from importlib import metadata

    rows: list[dict] = []
    try:
        lines = req_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return rows
    for line in lines:
        line = line.split("#", 1)[0].strip()
        m = re.match(r"^([A-Za-z0-9_.\-]+)\s*(?:(>=|==|<=|~=|!=|>|<)\s*([\w.]+))?", line)
        if not m:
            continue
        name, op, want = m.group(1), m.group(2) or "", m.group(3) or ""
        try:
            have = metadata.version(name)
        except metadata.PackageNotFoundError:
            have = ""
        ok = bool(have) and (not op or _satisfies(have, op, want))
        rows.append(
            {
                "name": name,
                "spec": f"{op}{want}" if op else "任意版本",
                "installed": have,
                "ok": ok,
            }
        )
    return rows


class ResourceRoutes:
    @staticmethod
    def _asset_receipt(result, pack_id):
        if code := result.get("error"):
            return {**result, "code": f"assets.{code}", "params": {"pack_id": pack_id}}
        return result

    async def resources(self):
        if (g := self._gone()) is not None:
            return g
        renderer = getattr(self.p, "renderer", None)
        if refresh := getattr(renderer, "refresh_asset_fonts", None):
            await asyncio.to_thread(refresh)
        manager = getattr(self.p, "asset_packs", None)
        assets = (
            await asyncio.to_thread(data_registry.asset_pack_status, manager)
            if manager is not None
            else None
        )
        enhanced_state = await asyncio.to_thread(self._enhanced_font_state, assets)
        return self._gone() or {
            "deps": deps_status(),
            "fonts": self._fonts_state(enhanced_state),
            "assets": assets,
        }

    async def deps_install(self):
        """按 requirements.txt 安装 / 升级（走 AstrBot 自己的 pip_installer：同一镜像、同一核心版本约束）。"""
        if (g := self._gone()) is not None:
            return g
        if self._deps_lock.locked():
            return _panel_error("dependencies.busy", "上一次安装还没结束")
        try:
            from astrbot.core import pip_installer
        except Exception:  # noqa: BLE001 - 旧版 / 非 AstrBot 环境
            return _panel_error(
                "dependencies.manual_install",
                "当前 AstrBot 版本没有提供依赖安装接口，请在后台手动安装",
            )
        async with self._deps_lock:
            t0 = time.perf_counter()
            try:
                await self._wait_for_operation(
                    pip_installer.install(requirements_path=str(REQUIREMENTS)), 900
                )
                msg, ok = "安装完成；已加载的模块要**重载插件**后才换成新版本", True
                diagnostic = None
            except _PanelClosed:
                return self._gone()
            except Exception as exc:  # noqa: BLE001
                diagnostic = _panel_diagnostic(exc)
                msg, ok = f"安装失败：{diagnostic}", False
            logger.info("面板安装依赖：%s", msg)
            return {
                "ok": ok,
                "detail": msg,
                "code": "dependencies.installed" if ok else "dependencies.install_failed",
                "params": {},
                "diagnostic": diagnostic,
                "ms": int((time.perf_counter() - t0) * 1000),
                "deps": deps_status(),
            }

    async def asset_packs_status(self):
        if (g := self._gone()) is not None:
            return g
        manager = getattr(self.p, "asset_packs", None)
        if manager is None:
            return _panel_error(
                "assets.asset_manager_unavailable",
                message_key="error.assets.failure",
                error="asset_manager_unavailable",
            )
        from ..render import locale_fonts

        locales = await self._locale_registry()
        result = data_registry.asset_pack_status(manager)
        font_packs = {row.font_pack_id for row in locales.catalog.values() if row.font_pack_id} | {
            view.spec.font_profile
            for view in locales.views.values()
            if view.spec.font_fallback == "text"
        }
        fonts = await asyncio.gather(
            *(asyncio.to_thread(locale_fonts, manager, pack_id) for pack_id in font_packs)
        )
        if (g := self._gone()) is not None:
            return g
        font_state = dict(zip(font_packs, fonts, strict=True))
        for row in result["packs"]:
            pack_id = row["pack_id"]
            if row["kind"] == "locale":
                if any(view.pack_id == pack_id for view in locales.views.values()):
                    row["consumer_state"] = "verified"
                else:
                    state = manager.snapshot_state(pack_id)
                    row["consumer_state"] = (
                        "snapshot_invalid"
                        if row["active_version"] and state == "not_installed"
                        else state
                    )
            elif pack_id in font_state:
                row["consumer_state"] = (
                    "verified" if font_state[pack_id] else manager.snapshot_state(pack_id)
                )
        return result

    async def asset_pack_install(self):
        if (g := self._gone()) is not None:
            return g
        return await self._asset_pack_change(install=True)

    async def asset_pack_rollback(self):
        if (g := self._gone()) is not None:
            return g
        return await self._asset_pack_change(install=False)

    async def _asset_pack_change(self, *, install):
        body = await self._body()
        if (g := self._gone()) is not None:
            return g
        permitted = {"pack_id", "retry"} if install else {"pack_id"}
        if body.keys() - permitted or not isinstance(body.get("pack_id"), str):
            return _panel_error(
                "assets.invalid_request",
                message_key="error.assets.failure",
                error="invalid_request",
            )
        manager = getattr(self.p, "asset_packs", None)
        if manager is None:
            return _panel_error(
                "assets.asset_manager_unavailable",
                message_key="error.assets.failure",
                error="asset_manager_unavailable",
            )
        try:
            if body["pack_id"] in self._asset_imports:
                raise AssetPackError("operation_conflict")
            if install:
                result = await manager.install_pack(
                    body["pack_id"], retry=body.get("retry", False), wait=False
                )
            else:
                result = await manager.rollback_pack(body["pack_id"])
            return self._gone() or self._asset_receipt(result, body["pack_id"])
        except AssetPackError as exc:
            return self._gone() or _panel_error(
                "assets." + exc.code, message_key="error.assets.failure", error=exc.code
            )

    async def asset_pack_import(self):
        if (g := self._gone()) is not None:
            return g
        try:
            params = {}
            for key, value in self._query_pairs():
                if key not in ("pack_id", "validate_only") or key in params:
                    raise AssetPackError("invalid_request")
                params[key] = value
            pack_id = params.get("pack_id")
            validate_only = "validate_only" in params
            if params and (not pack_id or (validate_only and params["validate_only"] != "1")):
                raise AssetPackError("invalid_request")
            manager = getattr(self.p, "asset_packs", None)
            if manager is None:
                return _panel_error(
                    "assets.asset_manager_unavailable",
                    message_key="error.assets.failure",
                    error="asset_manager_unavailable",
                )
            # AstrBot 的文件上传桥只传一个 file，且禁止在端点中带查询串。
            # 只用规范文件名选择随包登记项，绝不把来件名称用作文件路径。
            up = None
            filename = None
            if not params:
                up = await self._wait_for_operation(self._upload_file())
                filename = getattr(up, "filename", None)
                if not isinstance(filename, str) or len(filename) > 96:
                    raise AssetPackError("invalid_request")
                pack_id = filename.rpartition("-")[0]
            desc = manager.check_local_import(pack_id)
            if filename is not None and filename != f"{desc.pack_id}-{desc.version}.zip":
                raise AssetPackError("invalid_request")
            if pack_id in self._asset_imports:
                raise AssetPackError("operation_conflict")
            self._asset_imports.add(pack_id)
            try:
                if up is None:
                    up = await self._wait_for_operation(self._upload_file())
                if up is None:
                    raise AssetPackError("missing_file")

                async def chunks():
                    while True:
                        if self.closed:
                            raise AssetPackError("closed")
                        chunk = await self._read_upload(up, ASSET_BLOCK)
                        if chunk == b"":
                            return
                        yield chunk

                result = await manager.import_local_archive(
                    pack_id, chunks(), version=desc.version, validate_only=validate_only
                )
                return self._gone() or result
            finally:
                self._asset_imports.discard(pack_id)
        except _PanelClosed:
            return self._gone()
        except AssetPackError as exc:
            return self._gone() or _panel_error(
                "assets." + exc.code, message_key="error.assets.failure", error=exc.code
            )
        except asyncio.CancelledError:
            if (g := self._gone()) is not None:
                return g
            raise
