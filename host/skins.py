"""Data-only skins. The asset installer owns verification, extraction and recovery."""

from __future__ import annotations

import asyncio
import base64
from io import BytesIO
import json
import secrets
from pathlib import Path
from threading import RLock

from .webpanel import THEME_PRESETS, WebPanel, _write_config_changes

if "." in __package__:
    from ..core import paths
    from ..core.asset_packs import AssetPackManager, AssetPackError, load_manifest
    from ..core.profile import PROFILE
    from ..presentation import resources, workshop
else:
    from core import paths
    from core.asset_packs import AssetPackManager, AssetPackError, load_manifest
    from core.profile import PROFILE
    from presentation import resources, workshop

from . import interface_packs, pack_painter, recipes
from .contracts import ImagePort, RenderRequest

DATA = Path(resources.__file__).parent / "resources"


def painter_module():
    if "." in __package__:
        from ..presentation import render
    else:
        from presentation import render
    return render


class SkinLibrary:
    def __init__(self, host):
        self.host = host
        self.manager = AssetPackManager(host.data_dir, package_data=DATA, settings=lambda: host.cfg)
        self.path = host.data_dir / "skin-selection.json"
        self.root = host.data_dir
        self.lock = RLock()
        self.change = asyncio.Lock()
        self.builtin = {}
        self.installed = set()
        self.painter = None
        try:
            self.catalog = {
                d.pack_id[5:]: d for d in load_manifest(DATA).values() if d.kind == "skin"
            }
        except AssetPackError:
            self.catalog = {}
        try:
            saved = json.loads(self.path.read_bytes())
        except (ValueError, OSError, RecursionError):
            saved = {}
        self.layout_setting = PROFILE.layout_setting
        self.native = bool(self.layout_setting)
        self.base = PROFILE.default_skin
        if self.native and self.base not in self.catalog:
            self.base = "classic"
        key = saved.get("selected", self.base) if isinstance(saved, dict) else self.base
        # Respect an existing installation's choice even when fresh installs use a new layout.
        if self.layout_setting:
            key = host.cfg.get(self.layout_setting, key)
        self.selected = key if self.valid(key) else self.base
        if self.native:
            host.renderer.lab_card_layout = self.active()
        self.revision = secrets.randbits(44)
        self.downloads = recipes.Downloads()
        self.interfaces = interface_packs.Library(host, self.downloads)
        self.styles = {}
        if isinstance(saved, dict):
            for field in ("colors", "styles"):
                if not isinstance(saved.get(field), dict):
                    continue
                for name, value in saved[field].items():
                    if self.valid(name):
                        try:
                            self.styles[name] = workshop.Style.parse(
                                {"colors": value} if field == "colors" else value
                            )
                        except ValueError:
                            continue

    def valid(self, key):
        return isinstance(key, str) and (
            key == self.base or key in self.catalog or self.native and key == "classic"
        )

    def resolve(self, key):
        desc = self.catalog.get(key)
        if desc is None:
            return None

        def decode(snap):
            return resources.decode(
                key, snap.version, {p: snap.read_bytes(p) for p in snap.members}
            )

        with self.lock:
            value = self.manager.snapshot_value(desc.pack_id, decode)
            if value:
                self.installed.add(key)
                return value
            self.installed.discard(key)
            if key not in self.builtin:
                try:
                    self.builtin[key] = resources.bundled(desc)
                except (OSError, ValueError, KeyError):
                    self.builtin[key] = None
            return self.builtin[key]

    def status_item_installed(self, key):
        with self.lock:
            self.resolve(key)
            return key in self.installed

    def available(self, key):
        return self.valid(key) and (key not in self.catalog or self.resolve(key) is not None)

    def active(self):
        if self.available(self.selected):
            return self.selected
        if self.native and not self.available(self.base):
            return "classic"
        return self.base

    def draft(self, key, style=None, colors=None):
        if not self.available(key):
            raise ValueError("Skin unavailable")
        original = self.styles.get(key, workshop.DEFAULT)
        if style is not None:
            if colors is not None:
                raise ValueError("Conflicting colour formats")
            return workshop.Style.parse(style)
        if colors is None:
            return original
        # Backward-compatible input for colour controls in an already open panel.
        if not isinstance(colors, dict) or set(colors) - {*workshop.TINTS, "reset"}:
            raise ValueError("Bad colour map")
        values = dict(colors)
        reset = values.pop("reset", False)
        if type(reset) is not bool:
            raise ValueError("Bad colour reset")
        merged = {} if reset else dict(original.colors)
        return workshop.Style.parse({**original.document(), "colors": {**merged, **values}})

    def _save(self, key, styles, changes):
        previous = self.path.read_text("utf-8") if self.path.exists() else None
        data = {
            "schema": 1,
            "selected": key,
            "styles": {k: v.document() for k, v in styles.items()},
            "colors": {k: dict(v.colors) for k, v in styles.items() if v.colors},
        }
        paths.atomic_write_text(self.path, json.dumps(data, ensure_ascii=False), sync=True)
        config = getattr(self.host, "_config", None)
        if not changes or config is None:
            return
        try:
            _write_config_changes(config, changes)
        except Exception as exc:
            if previous is None:
                self.path.unlink(missing_ok=True)
            else:
                paths.atomic_write_text(self.path, previous, sync=True)
            raise ValueError("Cannot save skin selection") from exc

    def choose(self, key, colors=None, *, persist=True, style=None):
        with self.lock:
            draft = self.draft(key, style, colors)
            styles = {**self.styles, key: draft}
            changes = {self.layout_setting: key} if self.layout_setting else {}
            if persist:
                self._save(key, styles, changes)
            if changes:
                self.host.cfg.update(changes)
                self.host.renderer.lab_card_layout = key
            self.styles = styles
            self.selected = key
            self.revision += 1

    def _editor(self, key, skin):
        current = self.styles.get(key, workshop.DEFAULT)
        if not self.native and not skin:
            renderer = self.host.renderer
            default = renderer.workshop_colors()
        else:
            layout = skin.layout if skin else "classic"
            default = painter_module().theme_defaults(layout)
            if skin:
                default.update(skin.colors)
            if self.native:
                default.update(self.host.renderer._palettes[layout])
        hints = {slot: default[slot] for slot in workshop.TINTS}
        return {
            "defaults": hints,
            "colors": {**hints, **dict(current.colors)},
            "style": current.document(),
        }

    def status(self):
        rows = []
        history = (
            {r["pack_id"]: r["can_rollback"] for r in self.manager.status()["packs"]}
            if self.catalog
            else {}
        )
        choices = list(self.catalog)
        if self.native:
            choices.insert(0, "classic")
        else:
            choices.insert(0, self.base)
        with self.lock:
            for key in choices:
                desc = self.catalog.get(key)
                installed = False
                skin = self.resolve(key)
                if desc:
                    installed = key in self.installed
                editable = self._editor(key, skin) if self.available(key) else {}
                rows.append(
                    {
                        "id": key,
                        "available": self.available(key),
                        "bundled": not desc or self.builtin.get(key) is not None,
                        "installed": installed,
                        "rollback": history.get("skin-" + key, False),
                        **editable,
                        "version": skin.version if skin else desc.version if desc else "",
                        "size": desc.archive_max_bytes if desc else 0,
                    }
                )
            return {
                "active": self.active(),
                "revision": self.revision,
                "rows": rows,
                "presets": {row["key"]: row["colors"] for row in THEME_PRESETS if row["colors"]},
            }

    def binding(self, key):
        return resources.using(self.resolve(key))

    def _renderer(self, key, preview=False):
        renderer = self.host.renderer
        if self.native or key not in self.catalog:
            return renderer
        if self.painter is None:
            self.painter = painter_module().ImageRenderer(
                renderer.cache_dir, asset_packs=renderer.asset_packs, load_theme=False
            )
        return self.painter

    def paint(self, key, request, *, preview=False, colors=None, style=None):
        with self.lock:
            if not preview and not self.available(key):
                key = self.active()
            draft = self.draft(key, style, colors)
            request = workshop.arrange(request, draft)
            skin = self.resolve(key)
            renderer = self._renderer(key, preview)
            with workshop.using(draft), resources.using(skin):
                if not skin and not self.native:
                    if not draft.colors:
                        return ImagePort(renderer).render(request)
                    with renderer.workshop_theme(dict(draft.colors)):
                        return ImagePort(renderer).render(request)
                return self._paint_layout(renderer, skin, request, preview, draft)

    def _paint_layout(self, renderer, skin, request, preview, draft):
        kit = painter_module()
        layout = skin.layout if skin else "classic"
        previous = renderer.lab_card_layout
        previous_palettes = renderer._palettes
        prior = kit.theme_state()
        try:
            renderer.lab_card_layout = layout
            if renderer is not self.host.renderer or preview:
                renderer.reload_theme()
            native = renderer._palettes[layout] if self.native else {}
            colors = {**(skin.colors if skin else {}), **native, **dict(draft.colors)}
            renderer._palettes = {**renderer._palettes, layout: colors}
            options = kit.theme_state()
            options.update(layout=layout, colors=colors)
            kit.apply_theme(**options)
            return ImagePort(renderer).render(request)
        finally:
            renderer.lab_card_layout = previous
            renderer._palettes = previous_palettes
            kit.apply_theme(**prior)

    def preview(self, key, sample, colors=None, style=None):
        if "." in __package__:
            from ..presentation.lab_cards import sample as sample_card
        else:
            from presentation.lab_cards import sample as sample_card
        title, lines, footer = sample_card(sample)
        result = self.paint(
            key,
            RenderRequest(title, tuple(lines), footer, getattr(lines, "semantic", None)),
            preview=True,
            colors=colors,
            style=style,
        )
        if not result.path:
            raise ValueError("Preview unavailable")
        path = Path(result.path)
        try:
            with path.open("rb") as stream:
                from PIL import Image

                with Image.open(stream) as src:
                    src.thumbnail((720, 2800))
                    buf = BytesIO()
                    src.save(buf, format="PNG")
            return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
        finally:
            path.unlink(missing_ok=True)

    async def _install_data(self, key, data):
        async def stream():
            for start in range(0, len(data), 65536):
                yield data[start : start + 65536]

        await self.manager.import_local_archive(self.catalog[key].pack_id, stream())

    def _share(self, key, body):
        kind = body["format"]
        style = self.draft(key, body["style"])
        payload = recipes.export(self, key, style, kind, body["signed"])
        name = f"sdjk-{key}.{kind}"
        return {
            "ticket": self.downloads.put(payload, name, kind),
            "filename": name,
            "recipe": recipes.document(key, style, signed=body["signed"]).decode(),
        }

    async def _import_recipe(self, body):
        key, style, base = await asyncio.to_thread(recipes.unpack, self, body["data"])
        if base and not await asyncio.to_thread(self.available, key):
            await self._install_data(key, base)
            self.revision += 1
        result = await asyncio.to_thread(self.status)
        result["draft"] = {"id": key, "style": style.document()}
        return result

    async def apply(self, body):
        async with self.change:
            if not isinstance(body, dict):
                raise ValueError("Missing selection")
            key = body.get("id")
            op = body.get("op")
            if (
                not self.valid(key)
                or type(body.get("revision")) is not int
                or body["revision"] != self.revision
            ):
                raise ValueError("Invalid selection or revision")
            common = {"op", "id", "revision"}
            if op == "share" and set(body) == common | {"style", "format", "signed"}:
                return await asyncio.to_thread(self._share, key, body)
            if op == "recipe" and set(body) == common | {"data"}:
                return await self._import_recipe(body)
            if op == "select" and set(body) - {"colors", "style"} == common:
                await asyncio.to_thread(
                    self.choose, key, body.get("colors"), style=body.get("style")
                )
            else:
                if key not in self.catalog:
                    raise ValueError("Built-in skin")
                desc = self.catalog[key]
                if op == "import" and set(body) == {"op", "id", "revision", "data"}:
                    encoded = body["data"]
                    if (
                        not isinstance(encoded, str)
                        or len(encoded) > (desc.archive_max_bytes + 2) // 3 * 4
                    ):
                        raise ValueError("Archive too large")
                    data = base64.b64decode(encoded, validate=True)

                    await self._install_data(key, data)
                elif op == "rollback" and set(body) == {"op", "id", "revision"}:
                    await self.manager.rollback_pack(desc.pack_id)
                elif op == "remove" and set(body) == {"op", "id", "revision"}:
                    if not self.status_item_installed(key):
                        raise ValueError("No separately installed skin")
                    if self.selected == key and not self.native:
                        await asyncio.to_thread(self.choose, self.base)
                    await self.manager.uninstall_pack(desc.pack_id)
                elif op == "install" and set(body) == {"op", "id", "revision"}:
                    result = await self.manager.install_pack(desc.pack_id, retry=True)
                    if result.get("state") != "installed":
                        raise ValueError("Download failed")
                else:
                    raise ValueError("Invalid action")
                self.revision += 1
            return await asyncio.to_thread(self.status)


class SkinPort(ImagePort):
    def close(self):
        library = getattr(self.renderer, "skin_library", None)
        if library is not None:
            with library.lock:
                library.interfaces.close()
                library.downloads.clear()
                library.builtin.clear()
                library.installed.clear()
                library.manager.release_cached_data()
                if library.painter is not None:
                    library.painter.release_cached_data()
                    library.painter = None
        super().close()

    def render(self, request):
        library = getattr(self.renderer, "skin_library", None)
        if library is None:
            return super().render(request)
        binding = getattr(request, "interface", None)
        if binding is not None:
            try:
                return pack_painter.render(binding, self.renderer, request.fonts)
            except Exception as exc:
                # 任何一页异常都回落已有渲染路径，诊断不包含实际回复数据。
                reason = exc.reason if isinstance(exc, interface_packs.schema.Invalid) else "render"
                library.interfaces.fallback(binding.sheet.route, reason)
        try:
            return library.paint(library.active(), request)
        except (OSError, ValueError, KeyError, TypeError, AssetPackError):
            return super().render(request)


class SkinPanel(WebPanel):
    async def _overview_snapshot(self, reveal):
        result = await super()._overview_snapshot(reveal)
        store = getattr(getattr(self.p, "skin_library", None), "interfaces", None)
        if store and isinstance(result, dict) and "version" in result:
            result["interface_layout"] = store.overview()
        return result

    def routes(self):
        return [
            *super().routes(),
            (PROFILE.api_path("skin_download"), self.skin_download, ["GET"], "导出卡片样式"),
            (PROFILE.api_path("interface_list"), self.interface_list, ["GET"], "界面包与可用组件"),
            (PROFILE.api_path("interface_pack"), self.interface_pack, ["POST"], "界面包预览与管理"),
            (PROFILE.api_path("skin_list"), self.skin_list, ["GET"], "卡片皮肤"),
            (PROFILE.api_path("skin_change"), self.skin_change, ["POST"], "皮肤管理"),
            (PROFILE.api_path("skin_preview"), self.skin_preview, ["POST"], "皮肤预览"),
        ]

    async def interface_list(self):
        return self._gone() or self.p.skin_library.interfaces.status()

    async def interface_pack(self):
        if closed := self._gone():
            return closed
        try:
            try:
                from astrbot.api.web import request

                raw = await request.body()
            except ImportError:
                from quart import request

                raw = await request.get_data()
            body = interface_packs.archive.parse_request(raw)
            store = self.p.skin_library.interfaces
            if body.get("op") in ("preview", "review"):
                return await self._locked(lambda: store.request(body))
            async with self._save_lock:
                if closed := self._gone():
                    return closed
                return await asyncio.to_thread(store.request, body)
        except interface_packs.schema.Invalid as exc:
            return {"error": "invalid_interface", **exc.info()}
        except (
            KeyError,
            TypeError,
            ValueError,
            RecursionError,
            ImportError,
            RuntimeError,
            OSError,
        ):
            return {"error": "interface_unavailable", "code": "unavailable", "path": "interface"}

    async def skin_download(self):
        if closed := self._gone():
            return closed
        item = self.p.skin_library.downloads.take(self._query("ticket"))
        name, media, payload = item or ("", "application/octet-stream", b"")
        status = 200 if item else 404
        headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
        if item:
            headers["Content-Disposition"] = f'attachment; filename="{name}"'
        try:
            from astrbot.api.web import stream_response
        except ImportError:
            from quart import Response

            return Response(payload, status=status, content_type=media, headers=headers)
        return stream_response(
            iter([payload]), status_code=status, content_type=media, headers=headers
        )

    async def skin_list(self):
        return self._gone() or await asyncio.to_thread(self.p.skin_library.status)

    async def skin_change(self):
        if closed := self._gone():
            return closed
        try:
            body = await self._body()
            async with self._save_lock:
                if closed := self._gone():
                    return closed
                return await self.p.skin_library.apply(body)
        except (OSError, ValueError, KeyError, AssetPackError):
            return {"error": "skin_change_failed"}

    async def skin_preview(self):
        if closed := self._gone():
            return closed
        try:
            data = await self._body()
        except ValueError:
            return {"error": "invalid_skin"}
        if not isinstance(data, dict):
            return {"error": "invalid_skin"}
        key = data.get("id")
        sample = data.get("sample", "fissures")
        if (
            not self.p.skin_library.valid(key)
            or sample not in ("timers", "fissures", "wm", "relic", "help", "long")
            or set(data) - {"id", "sample", "colors", "style"}
        ):
            return {"error": "invalid_skin"}
        try:
            return {
                "image": await self._locked(
                    lambda: self.p.skin_library.preview(
                        key, sample, data.get("colors"), data.get("style")
                    )
                )
            }
        except (OSError, ValueError, KeyError):
            return {"error": "preview_unavailable"}
