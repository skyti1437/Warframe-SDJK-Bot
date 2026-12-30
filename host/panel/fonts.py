"""字体文件、下载、检测与选择。"""

from __future__ import annotations

import asyncio
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlsplit

from .operations import _PanelClosed, _panel_diagnostic, _panel_error
from .runtime import (
    AssetPackError,
    font_url_transport,
    logger,
    paths,
    private_url_reason,
    redact_httpcore_trace,
    suppress_httpx_request_log,
)


# 兼容资源接口中的旧用户字体文件状态。增强包由资产管理器安装。
FULL_FONTS = ("NotoSansCJK-Regular.ttc", "NotoSansCJK-Bold.ttc")

_MIN_FONT_BYTES = 8 * 1024 * 1024  # 完整字库每个约 19–20 MB；小于 8 MB 一定是错误页 / 截断

# 用户导入字体（URL / 上传）：小于 64 KB 不可能含中文；大于 64 MB 拒收（防误传）
_IMPORT_MIN_BYTES = 64 * 1024

_FONT_REPAIR_UNSET = object()  # 区分直接下载调用与明确「起初没有可修复旧文件」。

_IMPORT_MAX_BYTES = 64 * 1024 * 1024

_FONT_SUFFIXES = (".ttf", ".otf", ".ttc")


def safe_font_name(raw: str) -> str:
    """把 URL / 上传文件名清洗成安全的字体文件名；后缀不是 ttf/otf/ttc 返回空串。"""
    from urllib.parse import unquote

    name = Path(unquote(str(raw or "")).split("?", 1)[0].split("#", 1)[0]).name
    stem, dot, suf = name.rpartition(".")
    if not dot or "." + suf.lower() not in _FONT_SUFFIXES:
        return ""
    stem = re.sub(r"[^\w.\-]+", "_", stem).strip("._")[:80] or "font"
    # 同目录暂存名还包含版本后缀，按字节给多字节文件名留出空间。
    stem = stem.encode("utf-8")[:200].decode("utf-8", "ignore")
    return f"{stem}.{suf.lower()}"


def render_font_sample(path) -> str:
    """用指定字体画一张小样张，返回 PNG data URL。"""
    import base64
    import io

    from PIL import Image, ImageDraw, ImageFont

    from ..render import pick_cjk_face

    face = pick_cjk_face(path) or {"index": 0}
    big = ImageFont.truetype(str(path), 34, index=face["index"])
    small = ImageFont.truetype(str(path), 24, index=face["index"])
    img = Image.new("RGB", (900, 150), (19, 24, 35))
    d = ImageDraw.Draw(img)
    d.text((24, 18), "Warframe 仲裁 · 遗物 赏金 紫卡 ◆※★", font=big, fill=(240, 215, 154))
    d.text(
        (24, 74),
        # 后三个生僻字随包子集没有：样张就是要让人看到缺字。写成转义，因为
        # tests/test_render_overflow.py 把 core/*.py 的字符当卡片语料、要求子集全覆盖
        "犽 罅 魇 \u5f67 \u9f98 \U00020bb7　0123456789 ABCxyz □",
        font=small,
        fill=(236, 232, 222),
    )
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def font_id(path) -> str:
    import hashlib

    return hashlib.sha1(str(path).encode("utf-8")).hexdigest()[:12]


class FontRoutes:
    # ---- 依赖与资源 ----
    def _font_probe(self, path: Path) -> dict:
        from ..render import pick_cjk_face

        try:
            st = path.stat()
        except OSError:
            return {}
        key = (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size)
        cached = self._font_info.get(str(path))
        if cached is None or key != cached[0]:
            try:
                face = pick_cjk_face(path)
            except Exception:  # noqa: BLE001
                face = None
            info = {
                "size_mb": round(st.st_size / 1048576, 1),
                "family": (face or {}).get("name", ""),
                "ok": face is not None,
                "symbol_missing": "".join(
                    (face or {}).get("coverage", {}).get("symbol_missing", [])
                ),
            }
            self._font_info[str(path)] = key, info
            return info
        return cached[1]

    def _font_library(self, r) -> list[dict]:
        from ..render import _Fonts

        fonts = getattr(r, "fonts", None)
        reg, bold = getattr(fonts, "regular", None), getattr(fonts, "bold", None)
        seen: set[str] = set()
        out = []
        groups = (
            ("bundled", [p for p in _Fonts.PACKED if p.exists()]),
            ("user", _Fonts._user_fonts([r.user_font_dir])),
            ("system", [p for p in _Fonts.SYSTEM if p.exists()]),
        )
        for origin, paths_ in groups:
            for path in paths_:
                if str(path) in seen:
                    continue
                seen.add(str(path))
                info = self._font_probe(path)
                if not info:
                    continue
                out.append(
                    {
                        "id": font_id(path),
                        "file": path.name,
                        "origin": origin,
                        **info,
                        "regular": reg is not None and str(reg) == str(path),
                        "bold": bold is not None and str(bold) == str(path),
                    }
                )
        for removed in self._font_info.keys() - seen:
            del self._font_info[removed]
        if enhanced := getattr(fonts, "enhanced", None):
            version, faces = enhanced
            for slot, (name, data) in faces.items():
                in_use = fonts.slot_info(slot).get("origin") == "enhanced"
                out.append(
                    {
                        "id": f"enhanced:{version}:{name}",
                        "file": name,
                        "index": 0,
                        "origin": "enhanced",
                        "version": version,
                        "family": "Noto Sans CJK SC",
                        "style": slot.title(),
                        "weight": 700 if slot == "bold" else 400,
                        "size_mb": round(len(data) / 1048576, 1),
                        "ok": True,
                        "read_only": True,
                        "regular": in_use and slot == "regular",
                        "bold": in_use and slot == "bold",
                    }
                )
        return out

    def _font_path_of(self, r, fid: str) -> Optional[Path]:
        from ..render import _Fonts

        cands = list(_Fonts.PACKED) + _Fonts._user_fonts([r.user_font_dir]) + list(_Fonts.SYSTEM)
        return next((p for p in cands if p.exists() and font_id(p) == fid), None)

    def _save_appearance(self, r, update: dict) -> None:
        import json

        # 主题提交在渲染线程内执行，字体选择仍在事件循环；合并写入必须串行。
        with self._appearance_lock:
            app = r.load_appearance()
            for k, v in update.items():
                if v is None:
                    app.pop(k, None)
                else:
                    app[k] = v
            r.appearance_path.parent.mkdir(parents=True, exist_ok=True)
            paths.atomic_write_text(
                r.appearance_path, json.dumps(app, ensure_ascii=False, indent=1)
            )

    def _enhanced_font_state(self, assets=None):
        from ..render import _Fonts

        manager = getattr(self.p, "asset_packs", None)
        if assets is None and manager is not None:
            assets = manager.status()
        row = next(
            (p for p in (assets or {}).get("packs", []) if p["pack_id"] == _Fonts.ENHANCED), {}
        )
        active = row.get("active_version")
        if not active and not row.get("installed_versions") and not row.get("last_error"):
            return "absent"
        if (
            active
            and active == row.get("target_version")
            and active in row.get("installed_versions", [])
            and not row.get("last_error")
        ):
            pair = manager.snapshot_value(_Fonts.ENHANCED, _Fonts.decode_enhanced)
            if pair and pair[0] == active and set(pair[1]) == {"regular", "bold"}:
                return "ready"
        return "repair"

    def _fonts_state(self, enhanced_state=None) -> dict:
        r = getattr(self.p, "renderer", None)
        if r is not None and hasattr(r, "reload_fonts"):
            fonts = getattr(r, "fonts", None)
            # 字体文件可能被移走，当前字体缺失时重新选择。
            if fonts is not None and any(
                (p := getattr(fonts, slot, None)) is not None
                and getattr(fonts, "slot_info", lambda _: {})(slot).get("origin") != "enhanced"
                and not Path(p).exists()
                for slot in ("regular", "bold")
            ):
                r.reload_fonts()
        fonts = getattr(r, "fonts", None)
        kind = r.font_kind() if r is not None and hasattr(r, "font_kind") else "none"
        fdir = r.user_font_dir if r is not None and hasattr(r, "user_font_dir") else None
        have = {}
        for name in FULL_FONTS:
            try:
                f = fdir / name if fdir else None
                have[name] = round(f.stat().st_size / 1048576, 1) if f and f.exists() else 0
            except OSError:
                have[name] = 0
        app = r.load_appearance() if r is not None and hasattr(r, "load_appearance") else {}
        return {
            "kind": kind,
            "enhanced_state": enhanced_state or self._enhanced_font_state(),
            "regular": getattr(getattr(fonts, "regular", None), "name", ""),
            "bold": getattr(getattr(fonts, "bold", None), "name", ""),
            "files": have,
            "job": dict(self.font_job),
            "library": self._font_library(r) if fdir is not None else [],
            "auto": {"regular": not app.get("font_regular"), "bold": not app.get("font_bold")},
        }

    async def font_download(self):
        """安装冻结的增强 SC 字体包，页面轮询 resources 查看任务。"""
        if (g := self._gone()) is not None:
            return g
        r = getattr(self.p, "renderer", None)
        if r is None or not hasattr(r, "user_font_dir"):
            return _panel_error(
                "appearance.renderer_unavailable", "渲染器不可用（Pillow 未安装？先安装依赖）"
            )
        if getattr(self.p, "asset_packs", None) is None:
            return _panel_error(
                "assets.manager_unavailable", "资产包管理器不可用", fonts=self._fonts_state()
            )
        body = await self._body(optional=True)
        if (g := self._gone()) is not None:
            return g
        previous = self._font_task
        if previous and not previous.done():
            return {"started": False, "fonts": self._fonts_state()}
        enhanced_state = await asyncio.to_thread(self._enhanced_font_state)
        if (g := self._gone()) is not None:
            return g
        if self._font_task is not previous:
            return {"started": False, "fonts": self._fonts_state()}
        fonts = self._fonts_state(enhanced_state)
        if enhanced_state == "ready" and body.get("force") is not True:
            return {"started": False, "already_installed": True, "fonts": fonts}
        self.font_job = {
            "state": "running",
            "kind": "full",
            "file": "",
            "got": 0,
            "total": 0,
            "log": [],
        }
        self._font_task = asyncio.create_task(self._font_worker(r))
        return {"started": True, "fonts": {**fonts, "job": dict(self.font_job)}}

    async def font_import_url(self):
        """从用户给的 URL 下载一个字体到用户字体目录（后台任务，进度同完整字库）。"""
        if (g := self._gone()) is not None:
            return g
        r = getattr(self.p, "renderer", None)
        if r is None or not hasattr(r, "user_font_dir"):
            return _panel_error(
                "appearance.renderer_unavailable", "渲染器不可用（Pillow 未安装？先安装依赖）"
            )
        body = await self._body()
        if (g := self._gone()) is not None:
            return g
        url = body.get("url")
        if not isinstance(url, str) or len(url) > 8192:
            return _panel_error("fonts.invalid_url", "请填 http(s) 开头的字体文件直链")
        url = url.strip()
        try:
            parts = urlsplit(url)
            if (
                parts.scheme not in ("https", "http")
                or not parts.hostname
                or parts.username is not None
                or parts.port == 0
                or re.search(r"[\s\x00-\x1f\x7f\\]", url)
            ):
                raise ValueError
        except ValueError:
            return _panel_error("fonts.invalid_url", "请填 http(s) 开头的字体文件直链")
        name = safe_font_name(parts.path)
        if not name:
            return _panel_error("fonts.invalid_extension", "链接要以 .ttf / .otf / .ttc 结尾")
        # 字体直链默认拒绝本机和内网地址，可在配置中显式放行。
        if not bool((getattr(self.p, "cfg", {}) or {}).get("allow_private_urls", False)):
            why = await private_url_reason(url)
            if why:
                return _panel_error(
                    "fonts.address_unavailable", f"字体地址不可用：{why}", diagnostic=why
                )
        # 读取请求体 / 校验地址会让出事件循环，期间插件可能已停用。
        if (g := self._gone()) is not None:
            return g
        if (r.user_font_dir / name).exists():
            return _panel_error(
                "fonts.duplicate_import",
                f"已有同名字体 {name}，先删掉再导入",
                params={"name": name},
            )
        if self._font_task and not self._font_task.done():
            return _panel_error("fonts.download_busy", "已有字体下载在进行")
        self.font_job = {
            "state": "running",
            "kind": "import",
            "file": name,
            "got": 0,
            "total": 0,
            "log": [],
        }
        self._font_task = asyncio.create_task(self._import_worker(r, name, url))
        return {"started": True, "fonts": self._fonts_state()}

    async def _import_worker(self, renderer, name: str, url: str) -> None:
        import httpx

        job = self.font_job
        try:
            renderer.user_font_dir.mkdir(parents=True, exist_ok=True)
            proxy = str((getattr(self.p, "cfg", {}) or {}).get("proxy") or "") or None
            factory = self._http_factory or httpx.AsyncClient
            allow_private = bool(
                (getattr(self.p, "cfg", {}) or {}).get("allow_private_urls", False)
            )

            async def _guard(request) -> None:
                # 每一跳（含重定向后的地址）都重新校验，防止公网地址 302 到内网
                if not allow_private:
                    why = await private_url_reason(str(request.url))
                    if why:
                        raise httpx.RequestError(f"重定向目标不可用：{why}", request=request)

            kwargs = dict(
                timeout=httpx.Timeout(30.0, read=90.0),
                follow_redirects=True,
                proxy=proxy,
                event_hooks={"request": [_guard]},
            )
            if not allow_private and self._http_factory is None:
                # 自定义 transport 自己处理代理，禁止环境 mount 绕过目标固定。
                kwargs.pop("proxy")
                kwargs.update(transport=font_url_transport(proxy), trust_env=False)
                kwargs.pop("event_hooks")  # transport 校验并使用同一次解析结果。
            async with factory(**kwargs) as http:
                ok = await self._fetch_font(
                    http,
                    url,
                    renderer.user_font_dir / name,
                    job,
                    min_bytes=_IMPORT_MIN_BYTES,
                    max_bytes=_IMPORT_MAX_BYTES,
                    need_cjk=True,
                )
            job["state"] = "done" if ok else "failed"
            if ok:
                job["log"].append(f"{name} ✓ 已导入；在下面的字体列表里设为正文 / 粗体")
            logger.info("面板从 URL 导入字体 %s：%s", name, job["log"][-1:])
        except asyncio.CancelledError:
            job.update(state="failed", code="fonts.cancelled", params={})
            job["log"].append("已取消（插件停用 / 重载）")
            raise
        except Exception as exc:  # noqa: BLE001
            job.update(
                state="failed",
                code="fonts.fetch_failed",
                params={"file": name},
                diagnostic=_panel_diagnostic(exc),
            )
            job["log"].append(f"失败：{job['diagnostic']}")

    async def font_upload(self):
        """上传字体文件（bridge.upload，字段名 file）；校验含中文后放进用户字体目录。"""
        if (g := self._gone()) is not None:
            return g
        r = getattr(self.p, "renderer", None)
        if r is None or not hasattr(r, "user_font_dir"):
            return _panel_error(
                "appearance.renderer_unavailable", "渲染器不可用（Pillow 未安装？先安装依赖）"
            )
        try:
            return await self._wait_for_operation(self._save_font_upload(r))
        except _PanelClosed:
            return self._gone()

    async def _save_font_upload(self, r):
        up = await self._upload_file()
        if (g := self._gone()) is not None:
            return g
        if up is None:
            return _panel_error("upload.missing_file", "没有收到文件")
        name = safe_font_name(getattr(up, "filename", "") or "")
        if not name:
            return _panel_error(
                "fonts.invalid_file_extension", "只接受 .ttf / .otf / .ttc 字体文件"
            )
        dst = r.user_font_dir / name
        if dst.exists():
            return _panel_error(
                "fonts.duplicate_upload",
                f"已有同名字体 {name}，先删掉再上传",
                params={"name": name},
            )
        r.user_font_dir.mkdir(parents=True, exist_ok=True)
        tmp = None
        try:
            data = await self._read_upload(up, _IMPORT_MAX_BYTES + 1)
            if (g := self._gone()) is not None:
                return g
            if len(data) > _IMPORT_MAX_BYTES:
                return _panel_error("fonts.file_too_large", "文件超过 64 MB")
            if len(data) < _IMPORT_MIN_BYTES:
                return _panel_error("fonts.file_too_small", "文件太小，不像是含中文的字体")
            with tempfile.NamedTemporaryFile(dir=dst.parent, suffix=".part", delete=False) as out:
                tmp = Path(out.name)
                out.write(data)
            err = self._check_cjk_font(tmp)
            if err:
                return _panel_error("fonts.invalid_font", err)
            try:
                os.link(tmp, dst)  # 独占发布：其它上传 / 导入先完成时，保留其成果。
            except FileExistsError:
                return _panel_error(
                    "fonts.duplicate_upload",
                    f"已有同名字体 {name}，先删掉再上传",
                    params={"name": name},
                )
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
        logger.info("面板上传字体 %s（%.1f MB）", name, dst.stat().st_size / 1048576)
        return {"saved": name, "fonts": self._fonts_state()}

    @staticmethod
    def _check_cjk_font(path: Path) -> str:
        """能打开且常用汉字都有字形 ⇒ 返回空串；否则返回中文原因。"""
        from ..render import FONT_PROBE_HANZI, pick_cjk_face

        try:
            face = pick_cjk_face(path)
        except Exception as exc:  # noqa: BLE001
            return f"打不开这个字体：{_panel_diagnostic(exc)}"
        if face is None:
            return f"这个字体缺少常用汉字（检查字：{FONT_PROBE_HANZI}），卡片会出方块，没有导入"
        return ""

    async def font_select(self):
        """把某个字体设为正文 / 粗体（id = 列表里的 id；auto = 恢复自动挑选）。立即生效。"""
        if (g := self._gone()) is not None:
            return g
        r = getattr(self.p, "renderer", None)
        if r is None or not hasattr(r, "appearance_path"):
            return _panel_error("appearance.renderer_unavailable_short", "渲染器不可用")
        body = await self._body()
        if (g := self._gone()) is not None:
            return g
        slot, fid = str(body.get("slot") or ""), str(body.get("id") or "")
        if slot not in ("regular", "bold", "both"):
            return _panel_error("fonts.invalid_slot", "slot 只能是 regular / bold / both")
        if fid == "auto":
            path = None
        else:
            path = self._font_path_of(r, fid)
            if path is None:
                return _panel_error("fonts.not_found", "找不到这个字体")
            err = self._check_cjk_font(path)
            if err:
                return _panel_error("fonts.invalid_font", err)
        slots = ("regular", "bold") if slot == "both" else (slot,)
        self._save_appearance(r, {f"font_{s_}": (str(path) if path else None) for s_ in slots})
        r.reload_fonts()
        return {"fonts": self._fonts_state()}

    async def font_delete(self):
        if (g := self._gone()) is not None:
            return g
        r = getattr(self.p, "renderer", None)
        if r is None or not hasattr(r, "user_font_dir"):
            return _panel_error("appearance.renderer_unavailable_short", "渲染器不可用")
        body = await self._body()
        if (g := self._gone()) is not None:
            return g
        fid = str(body.get("id") or "")
        path = self._font_path_of(r, fid)
        if path is None or path.parent.resolve() != r.user_font_dir.resolve():
            return _panel_error(
                "fonts.delete_forbidden", "只能删除自己导入 / 下载到插件数据目录的字体"
            )
        with self._appearance_lock:
            app = r.load_appearance()
            previous = {k: app[k] for k in ("font_regular", "font_bold") if app.get(k) == str(path)}
            if previous:
                self._save_appearance(r, {k: None for k in previous})
            try:
                path.unlink(missing_ok=True)
            except OSError:
                if previous:
                    try:
                        self._save_appearance(r, previous)
                    finally:
                        # 回滚也可能写盘失败，内存选择以实际保存下来的配置为准。
                        r.reload_fonts()
                raise
            r.reload_fonts()
        logger.info("面板删除字体 %s", path.name)
        return {"deleted": path.name, "fonts": self._fonts_state()}

    async def font_sample(self):
        """字体样张（PNG data URL）：卡片上常见的字 + 生僻字 + 符号，看清这款字体长什么样、缺不缺字。"""
        if (g := self._gone()) is not None:
            return g
        r = getattr(self.p, "renderer", None)
        path = self._font_path_of(r, self._query("id", "")) if r is not None else None
        if path is None:
            return _panel_error("fonts.not_found", "找不到这个字体")
        return {"png": await asyncio.to_thread(render_font_sample, path)}

    async def _font_worker(self, renderer) -> None:
        job = self.font_job
        job["file"] = "fonts-sc-enhanced-1.0.0.zip"
        try:
            result = await self.p.asset_packs.install_pack("fonts-sc-enhanced")
            if result.get("error"):
                job.update(state="failed", code="assets." + result["error"], params={})
                job["log"].append(result["error"])
            else:
                await asyncio.to_thread(renderer.refresh_asset_fonts)
                job["state"] = "done"
        except asyncio.CancelledError:
            job.update(state="failed", code="fonts.cancelled", params={})
            job["log"].append("已取消（插件停用 / 重载）")
            raise
        except AssetPackError as exc:
            job.update(state="failed", code="assets." + exc.code, params={})
            job["log"].append(exc.code)
        except Exception as exc:  # noqa: BLE001
            job.update(
                state="failed",
                code="fonts.fetch_failed",
                params={"file": job["file"]},
                diagnostic=_panel_diagnostic(exc),
            )
            job["log"].append(f"失败：{job['diagnostic']}")

    @staticmethod
    def _font_identity(path: Path):
        try:
            stat = path.stat()
        except FileNotFoundError:
            return None
        return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns

    @classmethod
    async def _fetch_font(
        cls,
        http,
        url: str,
        dst: Path,
        job: dict,
        min_bytes: Optional[int] = None,
        max_bytes: Optional[int] = None,
        need_cjk: bool = False,
        _repair_identity: Any = _FONT_REPAIR_UNSET,
    ) -> bool:
        """流式下载到 .part，校验大小 + 能被 Pillow 打开（导入时还要含中文）后再改名；失败删掉半截文件。"""
        # 重载等待超时后，新旧实例仍可能重叠；各自只清理自己的下载文件。
        tmp = None
        cap = _IMPORT_MAX_BYTES if max_bytes is None else max_bytes
        try:
            if min_bytes is None:
                min_bytes = _MIN_FONT_BYTES  # 运行时取（测试会临时调小）

            # 一个字体的多源回退必须沿用起始身份，不能把后来上传的文件重新授权为旧文件。
            original = (
                cls._font_identity(dst)
                if _repair_identity is _FONT_REPAIR_UNSET
                else _repair_identity
            )
            if need_cjk:
                original = None
            repair = original if original is not None and original[2] < min_bytes else None
            with suppress_httpx_request_log():
                for _ in range(6):
                    async with http.stream(
                        "GET",
                        url,
                        headers={"Accept-Encoding": "identity"},
                        follow_redirects=False,
                        extensions={"trace": redact_httpcore_trace},
                    ) as resp:
                        if resp.next_request is not None:
                            target = resp.next_request.url
                            if target.scheme not in ("http", "https") or target.userinfo:
                                raise ValueError("字体地址无效")
                            url = str(target)
                            continue
                        resp.raise_for_status()
                        if resp.headers.get("Content-Encoding", "identity").lower() != "identity":
                            raise ValueError("不支持压缩传输")
                        job["total"] = int(resp.headers.get("Content-Length") or 0)
                        if not 0 <= job["total"] <= cap:
                            raise ValueError("字体超过大小上限")
                        job["got"] = 0
                        with tempfile.NamedTemporaryFile(
                            dir=dst.parent, suffix=".part", delete=False
                        ) as fh:
                            tmp = Path(fh.name)
                            async for chunk in resp.aiter_bytes(256 * 1024):
                                job["got"] += len(chunk)
                                if job["got"] > cap:
                                    raise ValueError("字体超过大小上限")
                                fh.write(chunk)
                        break
                else:
                    raise ValueError("字体地址跳转次数过多")
            if tmp.stat().st_size < min_bytes:
                raise ValueError(f"文件过小（{tmp.stat().st_size} 字节）")
            if need_cjk:
                err = cls._check_cjk_font(tmp)
                if err:
                    raise ValueError(err)
            else:
                from PIL import ImageFont

                ImageFont.truetype(str(tmp), 24, index=0)  # 打不开就不是字库
            # 小旧文件修复依赖插件的发布在同一事件循环、同步区间内无 await；
            # 身份比较不是外部进程写文件的 CAS。其它发布用 OS 独占创建保证不覆盖。
            if repair is not None and cls._font_identity(dst) == repair:
                tmp.replace(dst)
            else:
                os.link(tmp, dst)
            return True
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            job.update(
                code="fonts.fetch_failed",
                params={"file": dst.name},
                diagnostic=_panel_diagnostic(exc),
            )
            job["log"].append(f"{dst.name} 下载失败：{job['diagnostic']}")
            return False
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
