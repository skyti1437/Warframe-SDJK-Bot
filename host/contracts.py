"""Delivery contracts. Handlers and services return replies without importing these ports."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class RenderRequest:
    title: str
    lines: tuple[str, ...]
    footer: str
    semantic: Any = None
    fonts: Any = None
    interface: Any = None


@dataclass(frozen=True)
class RenderResult:
    path: str | None
    needs_fonts: bool = False
    fallback: str = ""


class CardRenderer(Protocol):
    def probe(self) -> bool: ...
    def render(self, request: RenderRequest) -> RenderResult: ...
    def close(self) -> None: ...


@dataclass(frozen=True)
class BackgroundPolicy:
    """按本次载入时的授权分别启动数据任务和订阅守护。"""

    data: bool
    push: bool
    warmup: bool = False


class ViewBundle(Protocol):
    panel: type
    renderer: type
    image_port: type[CardRenderer]
    manifest: tuple

    def message(self, host, event, message: str) -> str: ...
    def push_restriction(self, host, umo: str) -> str | None: ...
    def allow_push(self, host, umo: str) -> bool: ...
    def attach(self, host, actions_supported: bool) -> None: ...
    async def start(self, host) -> BackgroundPolicy: ...
    async def open(self, host, event, reply, parsed) -> tuple[Any, bool] | None: ...
    async def dispatch(self, host, event, action) -> Any: ...
    def web_routes(self, host) -> list[tuple]: ...
    async def close(self, host) -> None: ...


class ImagePort:
    """Adapts the synchronous card painter; the host owns its worker and output lifetime."""

    def __init__(self, renderer):
        self.renderer = renderer

    def probe(self):
        return self.renderer.available

    def render(self, request):
        renderer = self.renderer
        args = (request.title, list(request.lines), request.footer)
        kw = {"semantic": request.semantic} if request.semantic is not None else {}
        if request.fonts is not None or getattr(renderer, "asset_packs", None) is None:
            if request.fonts is not None:
                kw["fonts"] = request.fonts
            path = renderer.render(*args, **kw)
            needs = False
        else:
            path, needs = renderer.render_with_asset_fonts(*args, **kw)
        return RenderResult(path, needs, "" if path else "text")

    def close(self):
        self.renderer.release_cached_data()
