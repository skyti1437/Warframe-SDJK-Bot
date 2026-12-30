"""卡片预览、主题草稿与保存。"""

from __future__ import annotations

import asyncio
import math
import shutil
import tempfile
import time
import uuid
from contextlib import nullcontext
from pathlib import Path

from .operations import _PanelClosed, _PanelInputError, _panel_diagnostic, _panel_error
from .runtime import i18n, locale_fonts, logger, term, ui


# ---- 主题（外观）----
THEME_PRESETS = [
    {"key": "orokin", "name": "Orokin（默认）", "colors": {}},
    {
        "key": "kuva",
        "name": "赤毒",
        "colors": {
            "bg": "#140c0d",
            "panel": "#22171a",
            "line": "#4a2a26",
            "accent": "#d0584a",
            "highlight": "#f2a08a",
        },
    },
    {
        "key": "void",
        "name": "虚空",
        "colors": {
            "bg": "#070d14",
            "panel": "#0f1a26",
            "line": "#1f3442",
            "accent": "#7fc8d8",
            "highlight": "#c9f1ff",
        },
    },
    {
        "key": "ivory",
        "name": "象牙（浅色）",
        "colors": {
            "bg": "#ece6d8",
            "panel": "#f8f4ea",
            "line": "#d9c9a3",
            "accent": "#7b5b23",
            "highlight": "#614918",
            "ink": "#2a2620",
            "ink_dim": "#5a5448",
            "warn": "#87530c",
            # 浅底使用深类别色；不回落暗色主题的亮色。
            "cyan": "#0e6376",
            "violet": "#7044a0",
            "red": "#a1322a",
            "green": "#2a683f",
            "amber": "#87530c",
            "blue": "#315f91",
            "magenta": "#933d73",
            "teal": "#17695d",
            "steel": "#3d5c7c",
            "blueprint": "#7e4a0f",
            "rarity_gold": "#8a6a00",
            "rarity_silver": "#4a5b71",
            "rarity_bronze": "#a3501f",
        },
    },
]

# 预览样卡：用正式版式展示分区、列表、遗物档位、注释、警示、页码和页脚。
PREVIEW_TITLE = "外观预览（第1/2页）"

PREVIEW_LINES = [
    "◆ 当前仲裁",
    "◆ 节点：Zeugma（火卫一）　生存　I系",
    "◆ 剩余：3小时12分",
    "◆ 遗物与部件",
    "· [古纪] Lith A1　⟦g⟧Gyre Prime 系统蓝图⟦/g⟧　100杜卡德",
    "· [前纪] Meso K10　⟦s⟧Protea Prime 头部⟦/s⟧　45杜卡德",
    "· [中纪] Neo V8　⟦b⟧Akbolto Prime 枪管⟦/b⟧　15杜卡德",
    "· [后纪] Axi A2　满级 ★　▲12%　▼3%",
    "※ 注释面板：数据来自社区实测，仅供参考",
    "※ ⚠ 警示面板：排期表即将到期",
]

PREVIEW_FOOT = "平台：PC · 来源 外观预览"

PREVIEW_EN = (
    "Appearance Preview (Page 1/2)",
    [
        "◆ Current Arbitration",
        "◆ Node: Zeugma (Phobos)　Survival　Infested",
        "◆ Time: 3h 12m left",
        "◆ Relics & Parts",
        "· [Lith] Lith A1　⟦g⟧Gyre Prime Systems Blueprint⟦/g⟧　100 Ducats",
        "· [Meso] Meso K10　⟦s⟧Protea Prime Neuroptics⟦/s⟧　45 Ducats",
        "· [Neo] Neo V8　⟦b⟧Akbolto Prime Barrel⟦/b⟧　15 Ducats",
        "· [Axi] Axi A2　Max Rank ★　▲12%　▼3%",
        "※ Notes: Community test data for reference",
        "※ ⚠ Warning: The rotation schedule is about to expire",
    ],
    "Platform: PC · Source: Appearance Preview",
)


def _panel_sample():
    sample = PREVIEW_EN if i18n.is_en() else (PREVIEW_TITLE, PREVIEW_LINES, PREVIEW_FOOT)
    if not i18n.locale_view():
        return sample
    title, lines, footer = sample
    lines = list(lines)
    lines[0] = ui("preview.arbitration")
    lines[1] = ui(
        "preview.node",
        name=term("node:ClanNode11", "name").display(),
        system=term("node:ClanNode11", "system").display(),
        mission=term("MT_SURVIVAL", "name").display(),
        faction=term("faction:FC_INFESTATION", "name").display(),
    )
    lines[2] = ui("preview.time", time="3h 12m")
    lines[3] = ui("preview.relics")
    if i18n.uses_tc_pack():

        def relic(era, category):
            tier = term(f"/Lotus/Language/Relics/Era_{era}", "text").display()
            name = term(
                "/Lotus/Language/Relics/VoidProjectionName",
                "text",
                parameters={"ERA": tier, "CATEGORY": category},
            ).display()
            return tier, name

        rewards = (
            ("LITH", "A1", "warframerecipes/gyreprimesystemscomponent", "g", 100),
            ("MESO", "K10", "warframerecipes/proteaprimehelmetcomponent", "s", 45),
            ("NEO", "V8", "weapons/weaponparts/akboltoprimebarrel", "b", 15),
        )
        currency = term("/Lotus/Language/Items/PrimeBucks", "text").display()
        lines = lines[:4]
        for era, category, asset, style, amount in rewards:
            tier, name = relic(era, category)
            reward = term("/lotus/types/recipes/" + asset, "name").display()
            lines.append(
                ui(
                    "preview.reward",
                    tier=tier,
                    relic=name,
                    reward=f"⟦{style}⟧{reward}⟦/{style}⟧",
                    ducats=f"{amount} {currency}",
                )
            )
        tier, name = relic("AXI", "A2")
        lines.extend(
            (
                ui("preview.ranked", tier=tier, relic=name),
                ui("preview.note"),
                ui("preview.warning"),
            )
        )
        footer = ui("preview.footer")
    return ui("preview.title", page=1, pages=2), lines, footer


_IMG_MAX_BYTES = 15 * 1024 * 1024

_IMG_MAX_SIDE = {"bg": 2400, "logo": 512}

_THEME_DRAFT_TTL = 1800

_THEME_DRAFT_LIMIT = 8


class ThemeRoutes:
    # ---- 主题 ----
    def _renderer(self):
        r = getattr(self.p, "renderer", None)
        return r if r is not None and hasattr(r, "reload_theme") else None

    async def _locked(self, fn):
        """在 main 的渲染锁里跑（主题是模块级状态：预览「套用→渲染→还原」不能和正常出图交错）。"""
        cls = type(self.p)
        lock = getattr(cls, "_render_lock", None)
        if lock is None:
            lock = asyncio.Lock()
            try:
                cls._render_lock = lock
            except Exception:  # noqa: BLE001
                pass

        async def run():
            async with lock:
                if self.closed:
                    raise _PanelClosed
                return await asyncio.to_thread(fn)

        # HTTP 请求取消不能停止工作线程；由独立任务持锁，直到主题恢复与文件清理完成。
        task = asyncio.create_task(run())
        self._render_tasks.add(task)

        def finished(done):
            self._render_tasks.discard(done)
            if self.closed and not self._render_tasks:
                self._preview_r = None
            if (
                not done.cancelled()
                and (exc := done.exception()) is not None
                and not isinstance(exc, _PanelClosed)
            ):
                logger.warning("面板渲染操作失败：%s", type(exc).__name__)

        task.add_done_callback(finished)
        return await asyncio.shield(task)

    def _theme_candidate(self, body: dict) -> dict:
        from ..render import BG_FITS, BG_POSITIONS, BG_SCALE_RANGE, THEME_SLOTS, parse_hex_color

        keys = {k for k, *_ in THEME_SLOTS}
        raw_colors = body.get("colors", {})
        if (
            not isinstance(raw_colors, dict)
            or any(type(body[k]) is not bool for k in ("use_bg", "use_logo") if k in body)
            or any(not isinstance(body[k], str) for k in ("bg_fit", "bg_pos") if k in body)
        ):
            raise _PanelInputError("主题参数格式无效")
        colors = {}
        for k, v in raw_colors.items():
            if k not in keys:
                continue
            if not isinstance(v, str):
                raise _PanelInputError("主题颜色无效")
            if rgb := parse_hex_color(v):
                colors[k] = "#%02x%02x%02x" % rgb

        def _f(name, lo, hi, dflt):
            raw = body.get(name, dflt)
            if type(raw) not in (int, float, str):
                raise _PanelInputError("主题数值无效")
            try:
                value = float(raw)
            except ValueError:
                return dflt
            except OverflowError:
                raise _PanelInputError("主题数值无效") from None
            if not math.isfinite(value):
                raise _PanelInputError("主题数值无效")
            return max(lo, min(hi, value))

        return {
            "colors": colors,
            "bg_dim": _f("bg_dim", 0.0, 0.95, 0.55),
            "panel_alpha": _f("panel_alpha", 0.3, 1.0, 1.0),
            "bg_image": bool(body.get("use_bg")),
            "logo": bool(body.get("use_logo")),
            "bg_fit": body.get("bg_fit") if body.get("bg_fit") in BG_FITS else "cover",
            "bg_pos": body.get("bg_pos") if body.get("bg_pos") in BG_POSITIONS else "c",
            "bg_scale": round(_f("bg_scale", *BG_SCALE_RANGE, 60)),
        }

    async def theme(self):
        if (g := self._gone()) is not None:
            return g
        from ..render import THEME_SLOTS, theme_defaults

        r = self._renderer()
        if r is None:
            return _panel_error(
                "appearance.renderer_unavailable", "渲染器不可用（Pillow 未安装？先安装依赖）"
            )

        def snapshot():
            with self._appearance_lock:
                return (
                    r.load_appearance().get("theme") or {},
                    (r.theme_dir / "bg.png").is_file(),
                    (r.theme_dir / "logo.png").is_file(),
                )

        t, has_bg, has_logo = await asyncio.to_thread(snapshot)
        if (g := self._gone()) is not None:
            return g
        dflt = theme_defaults()
        cur = t.get("colors") or {}
        return {
            "slots": [
                {
                    "key": k,
                    "label": lab,
                    "where": where,
                    "group": grp,
                    "default": dflt[k],
                    "value": cur.get(k, dflt[k]),
                }
                for k, lab, where, _c, grp in THEME_SLOTS
            ],
            "bg_dim": t.get("bg_dim", 0.55),
            "panel_alpha": t.get("panel_alpha", 1.0),
            "use_bg": bool(t.get("bg_image")),
            "use_logo": bool(t.get("logo")),
            "bg_fit": t.get("bg_fit") or "cover",
            "bg_pos": t.get("bg_pos") or "c",
            "bg_scale": t.get("bg_scale", 60),
            "has_bg": has_bg,
            "has_logo": has_logo,
            "presets": THEME_PRESETS,
        }

    def _draft_images(self, versions) -> dict[str, bytes]:
        if not isinstance(versions, dict):
            raise _PanelInputError("图片草稿版本无效")
        images = {}
        with self._draft_lock:
            for kind, token in versions.items():
                draft = self._theme_drafts.get(token) if isinstance(token, str) else None
                if draft is None or draft[0] != kind or draft[2] <= self._monotonic():
                    raise _PanelInputError("图片草稿已失效，请重新上传")
                images[kind] = draft[1]
        return images

    async def theme_draft_release(self):
        if (g := self._gone()) is not None:
            return g
        body = await self._body()
        if (g := self._gone()) is not None:
            return g
        tokens = body.get("tokens")
        if not isinstance(tokens, list) or not all(isinstance(t, str) for t in tokens):
            return _panel_error("appearance.invalid_draft", "图片草稿版本无效")
        with self._draft_lock:
            for token in tokens:
                self._theme_drafts.pop(token, None)
        return {"released": True}

    async def theme_preview(self):
        """用候选主题渲染一张样卡（不保存），返回 PNG data URL。"""
        if (g := self._gone()) is not None:
            return g
        r = self._renderer()
        if r is None:
            return _panel_error(
                "appearance.renderer_unavailable", "渲染器不可用（Pillow 未安装？先安装依赖）"
            )
        body = await self._body()
        if (g := self._gone()) is not None:
            return g
        cand = self._theme_candidate(body)
        locate = body.get("locate")

        locales = await self._locale_registry()

        def run():
            import base64
            from io import BytesIO
            from PIL import Image

            from .. import render as R

            if self._preview_r is None:
                self._preview_r = R.ImageRenderer(r.cache_dir.parent / "cards_preview")
            images = self._draft_images(body.get("image_drafts", {}))
            options = dict(cand)
            for kind, key in (("bg", "bg_image"), ("logo", "logo")):
                if cand[key] and kind in images:
                    with Image.open(BytesIO(images[kind])) as image:
                        options[key] = image.copy()
                else:
                    options[key] = r.theme_image(kind) if cand[key] else None
            colors = options.pop("colors")

            def render_sample(palette, sample, fonts=None):
                R.apply_theme(palette, **options)
                kwargs = {"fonts": fonts} if fonts is not None else {}
                path = self._preview_r.render(*sample, **kwargs)
                if not path:
                    return None
                try:
                    return Path(path).read_bytes()
                finally:
                    Path(path).unlink(missing_ok=True)

            def locate_slot(data, slot, color, sample, fonts):
                from io import BytesIO

                from PIL import Image, ImageChops

                marked = render_sample({**colors, slot: color}, sample, fonts)
                if not marked:
                    return data, None
                with Image.open(BytesIO(data)) as base, Image.open(BytesIO(marked)) as tinted:
                    changed = (
                        base.size != tinted.size
                        or ImageChops.difference(
                            base.convert("RGB"), tinted.convert("RGB")
                        ).getbbox()
                    )
                return (marked, color) if changed else (data, None)

            saved = R.theme_state()
            cfg = getattr(self.p, "cfg", {}) or {}
            result = {}
            try:
                with i18n.use_registry(locales), i18n.use_lang(cfg.get("default_language")):
                    from ..render import font_notice

                    manager = getattr(r, "asset_packs", None)
                    status = i18n.language_status(
                        cfg.get("default_language"),
                        locales,
                        manager=manager,
                        cards=True,
                        font_probe=locale_fonts,
                    )
                    result.update(status, language=i18n.current_lang())
                    sample = _panel_sample()
                    fonts = None
                    font_pack = i18n.required_font_pack()
                    if font_pack:
                        fonts = r.locale_fonts()
                    else:
                        if refresh := getattr(r, "refresh_asset_fonts", None):
                            refresh()
                        self._preview_r.fonts = r.fonts
                    data = render_sample(colors, sample, fonts) if fonts or not font_pack else None
                    if not data:
                        if not font_pack:
                            raise RuntimeError("渲染失败")
                        state = (
                            "coverage"
                            if fonts
                            else manager.snapshot_state(font_pack)
                            if manager
                            else "not_installed"
                        )
                        return {
                            **result,
                            "text": R.text_card(*sample),
                            "reason": "font_coverage" if fonts else "font_unavailable",
                            "recovery_action": None if fonts else "restore_font_pack",
                            "font_notice": font_notice(state),
                            "font_state": state,
                        }
                    if isinstance(locate, str) and locate in (defaults := R.theme_defaults()):
                        # 与同一份草稿的正常样卡对拍。色槽已是品红时改用亮青，仍可看出位置。
                        color = (
                            "#00eaff"
                            if colors.get(locate, defaults[locate]) == "#ff2bd6"
                            else "#ff2bd6"
                        )
                        data, marker = locate_slot(data, locate, color, sample, fonts)
                        result["locator"] = {"slot": locate, "color": marker}
            finally:
                R.apply_theme(**saved)
            result["png"] = "data:image/png;base64," + base64.b64encode(data).decode()
            return result

        t0 = time.perf_counter()
        try:
            result = await self._locked(run)
        except _PanelClosed:
            return self._gone()
        except _PanelInputError as exc:
            return _panel_error(
                "appearance.invalid_draft",
                str(exc),
                message_key="word.the_image_draft_is_no_longer_available_upload_it_again",
            )
        except Exception as exc:  # noqa: BLE001
            return _panel_error(
                "appearance.preview_failed", "预览失败", diagnostic=_panel_diagnostic(exc)
            )
        return {**result, "ms": int((time.perf_counter() - t0) * 1000)}

    async def theme_save(self):
        """保存主题到 appearance.json 并立即套用（新出的卡片马上换肤，不用重载）。"""
        if (g := self._gone()) is not None:
            return g
        r = self._renderer()
        if r is None:
            return _panel_error("appearance.renderer_unavailable_short", "渲染器不可用")
        from ..render import theme_defaults

        body = await self._body()
        if (g := self._gone()) is not None:
            return g
        cand = self._theme_candidate(body)
        dflt = theme_defaults()
        cand["colors"] = {k: v for k, v in cand["colors"].items() if v != dflt.get(k)}

        def commit():
            versions = body.get("image_drafts", {})
            images = self._draft_images(versions)
            for kind, key in (("bg", "bg_image"), ("logo", "logo")):
                cand[key] = cand[key] and (kind in images or (r.theme_dir / f"{kind}.png").exists())
            if images:
                r.theme_dir.mkdir(parents=True, exist_ok=True)
            with (
                tempfile.TemporaryDirectory(dir=r.theme_dir) if images else nullcontext() as tmp,
                self._appearance_lock,
            ):
                old_theme = r.load_appearance().get("theme")
                installed = []
                config_saved = False
                try:
                    for kind, data in images.items():
                        stage = Path(tmp)
                        dst = r.theme_dir / f"{kind}.png"
                        if dst.exists():
                            shutil.copyfile(dst, stage / (kind + ".old"))
                        (stage / kind).write_bytes(data)
                        (stage / kind).replace(dst)
                        installed.append(kind)
                    self._save_appearance(r, {"theme": cand})
                    config_saved = True
                    r.reload_theme()
                except Exception:
                    for kind in reversed(installed):
                        dst, old = r.theme_dir / f"{kind}.png", stage / (kind + ".old")
                        if old.exists():
                            old.replace(dst)
                        else:
                            dst.unlink()
                    if config_saved:
                        self._save_appearance(r, {"theme": old_theme})
                        r.reload_theme()
                    raise
                with self._draft_lock:
                    for token in versions.values():
                        self._theme_drafts.pop(token, None)

        try:
            await self._locked(commit)
        except _PanelClosed:
            return self._gone()
        except _PanelInputError as exc:
            return _panel_error(
                "appearance.invalid_draft",
                str(exc),
                message_key="word.the_image_draft_is_no_longer_available_upload_it_again",
            )
        except (ValueError, OSError) as exc:
            return _panel_error(
                "appearance.save_failed", "主题保存失败", diagnostic=_panel_diagnostic(exc)
            )
        logger.info("面板保存主题：%s", cand)
        return {"saved": cand}

    async def _theme_upload(self, kind: str):
        if (g := self._gone()) is not None:
            return g
        r = self._renderer()
        if r is None:
            return _panel_error("appearance.renderer_unavailable_short", "渲染器不可用")
        self._expire_caches()
        with self._draft_lock:
            if len(self._theme_drafts) + self._theme_uploads >= _THEME_DRAFT_LIMIT:
                return _panel_error(
                    "appearance.draft_capacity", "图片草稿已满，请先保存或撤销已有草稿"
                )
            self._theme_uploads += 1
        try:
            return await self._wait_for_operation(self._read_theme_draft(kind))
        except _PanelClosed:
            return self._gone()
        finally:
            with self._draft_lock:
                self._theme_uploads -= 1

    async def _read_theme_draft(self, kind: str):
        up = await self._upload_file()
        if (g := self._gone()) is not None:
            return g
        if up is None:
            return _panel_error("upload.missing_file", "没有收到文件")
        data = await self._read_upload(up, _IMG_MAX_BYTES + 1)
        if (g := self._gone()) is not None:
            return g
        if len(data) > _IMG_MAX_BYTES:
            return _panel_error("appearance.image_too_large", "图片超过 15 MB")

        def run():
            import io

            from PIL import Image

            with Image.open(io.BytesIO(data)) as im:
                if im.width * im.height > 40_000_000:
                    raise ValueError("图片像素太多")
                im.load()
                im = im.convert("RGBA" if kind == "logo" else "RGB")
            side = _IMG_MAX_SIDE[kind]
            if max(im.size) > side:
                k = side / max(im.size)
                im = im.resize(
                    (max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS
                )
            with io.BytesIO() as png:
                im.save(png, "PNG")
                return im.size, png.getvalue()

        try:
            size, png = await self._upload_thread(run)
        except Exception as exc:  # noqa: BLE001
            return _panel_error(
                "appearance.invalid_image",
                "不是能识别的图片",
                diagnostic=_panel_diagnostic(exc),
            )
        if (g := self._gone()) is not None:
            return g
        token = uuid.uuid4().hex
        with self._draft_lock:
            self._theme_drafts[token] = (kind, png, self._monotonic() + _THEME_DRAFT_TTL)
        self._expire_caches()
        return {"kind": kind, "size": list(size), "draft": token}

    async def theme_upload_bg(self):
        return await self._theme_upload("bg")

    async def theme_upload_logo(self):
        return await self._theme_upload("logo")

    async def theme_image_delete(self):
        if (g := self._gone()) is not None:
            return g
        r = self._renderer()
        body = await self._body()
        if (g := self._gone()) is not None:
            return g
        kind = str(body.get("kind") or "")
        if r is None or kind not in ("bg", "logo"):
            return _panel_error("appearance.invalid_image_kind", "kind 只能是 bg / logo")

        def commit():
            # 先提交配置；它失败时不动原图。unlink失败则回滚本次theme改动。
            # 同实例的字体配置合并写入不能穿过提交/回滚区间；锁内仅同步短操作。
            with self._appearance_lock:
                app = r.load_appearance()
                previous = app.get("theme")
                t = dict(previous or {})
                key = "bg_image" if kind == "bg" else "logo"
                changed = bool(t.get(key))
                if changed:
                    t[key] = False
                    self._save_appearance(r, {"theme": t})
                try:
                    (r.theme_dir / f"{kind}.png").unlink(missing_ok=True)
                except OSError:
                    if changed:
                        try:
                            self._save_appearance(r, {"theme": previous})
                        finally:
                            # 回滚本身也失败时，以实际磁盘配置为准，错误仍向上传播。
                            r.reload_theme()
                    raise
                r.reload_theme()

        try:
            await self._locked(commit)
        except _PanelClosed:
            return self._gone()
        return {"deleted": kind}
