"""One stateless router per package. All request and session state lives on the instance."""

from __future__ import annotations

from collections.abc import Mapping
from importlib import import_module

if "." in __package__:
    from ..core.profile import PROFILE
else:
    from core.profile import PROFILE

from . import fissure_view, loadout_compare
from .contracts import BackgroundPolicy
from .skins import SkinLibrary, SkinPort


# Only declared delivery channels are eligible. A live adapter can veto delivery.
_PUSH_CHANNELS = frozenset(
    {
        "aiocqhttp",
        "discord",
        "kook",
        "qq_official",
        "qq_official_webhook",
        "slack",
        "telegram",
        "webchat",
    }
)


def _destination(host, origin: str):
    """Resolve the saved instance ID through AstrBot, never a display name."""
    try:
        pid = (origin or "").partition(":")[0]
        instance = host.context.get_platform_inst(pid) if pid else None
        if instance is not None:
            return instance, instance.meta()
    except Exception:
        pass
    return None, None


def platform_meta(host, origin: str):
    return _destination(host, origin)[1]


def _profile_allows_push(host, origin: str) -> bool:
    """后台推送不经过消息唤醒管道，每次按实际投递地址核对当前会话配置。"""
    context = getattr(host, "context", None)
    get_config = getattr(context, "get_config", None)
    if not callable(get_config):
        # 无会话配置接口的旧宿主沿用通道和群开关。
        return not hasattr(context, "astrbot_config_mgr")
    try:
        config = get_config(umo=origin)
        if not isinstance(config, Mapping):
            return False
        enabled = config.get("plugin_set", ["*"])
        disabled = config.get("disabled_plugins", [])
        if not isinstance(enabled, list) or not isinstance(disabled, list):
            return False
        return PROFILE.plugin_id not in disabled and (
            enabled == ["*"] or PROFILE.plugin_id in enabled
        )
    except Exception:
        # 无法确认目标配置时不回退到默认配置，下一轮重新核对。
        return False


def _channel_restriction(host, origin: str) -> str | None:
    adapter, meta = _destination(host, origin)
    name = getattr(meta, "name", None)
    support = getattr(meta, "support_proactive_message", None)
    if support is not None and support is not True:
        return "push.replies_only"
    if not isinstance(name, str) or name not in _PUSH_CHANNELS:
        return "push.replies_only"
    if name not in {"qq_official", "qq_official_webhook"}:
        return None
    # AstrBot 4.30.4 can return success without sending after a cold restart.
    # Mirror its group lookup read-only. Never fabricate a scene or a reply token.
    _, _, address = origin.partition(":")
    kind, _, session = address.partition(":")
    if kind == "GroupMessage":
        if getattr(adapter, "_allow_group_proactive_send", True) is not True:
            return "push.replies_only"
        scenes = getattr(adapter, "_session_scene", None)
        if isinstance(scenes, dict):
            scene = scenes.get(session.rsplit("_", 1)[-1])
            if not scene:
                return "push.qq_waiting"
            if scene != "group":
                return "push.replies_only"
    return None


class BaseViews:
    manifest = PROFILE.views
    image_port = SkinPort

    def __init__(self):
        self.routes = {}
        for spec, handler in self.bindings():
            binding = next((v for v in self.manifest if v.name == spec["name"]), None)
            if (
                binding is None
                or binding.target != spec["target"]
                or binding.version != spec["version"]
                or list(map(PROFILE.action_id, binding.actions)) != spec["actions"]
            ):
                raise ValueError("View declaration differs from its registered actions")
            for key in spec["actions"]:
                if key in self.routes:
                    raise ValueError("Repeated view action")
                self.routes[key] = (binding, handler)
        declared = {PROFILE.action_id(key) for v in self.manifest for key in v.actions}
        if declared != self.routes.keys():
            raise ValueError("Unbound view action")

    def bindings(self):
        return (
            (fissure_view.VIEW_SPEC, lambda host, event: host._fissure_watch.handle(event)),
            (
                loadout_compare.VIEW_SPEC,
                lambda host, event: loadout_compare.handle_compare_action(host, event),
            ),
        )

    def attach(self, host, actions_supported):
        host.skin_library = SkinLibrary(host)
        host.renderer.skin_library = host.skin_library
        host._card_renderer = self.image_port(host.renderer)
        host._fissure_watch = fissure_view.FissureWatch(host) if actions_supported else None

    def web_routes(self, host):
        endpoints = []
        used = set()
        for path, handler, methods, description in host._panel.routes():
            keys = {(path, method) for method in methods}
            if (
                not path.startswith(PROFILE.api_path(""))
                or not callable(handler)
                or not keys
                or len(keys) != len(methods)
                or used.intersection(keys)
            ):
                raise ValueError("Repeated or foreign panel endpoint")
            used.update(keys)
            endpoints.append((path, handler, methods, description))
        return endpoints

    async def start(self, host):
        return BackgroundPolicy(data=True, push=True)

    def message(self, host, event, message):
        return message

    async def open(self, host, event, reply, parsed):
        watch = getattr(host, "_fissure_watch", None)
        if watch is None:
            return None
        view = watch.open(event, reply)
        if view is None:
            view = loadout_compare.compare_view_result(event, reply)
        return (view, False) if view is not None else None

    async def dispatch(self, host, event, action):
        target = self.routes.get(action.action_id)
        if target is None:
            return None
        spec, handler = target
        view = getattr(action, "view", None)
        if (
            getattr(action, "source", None) != "view"
            or not view
            or view.name != spec.name
            or view.version != spec.version
        ):
            raise ValueError("Invalid view or version")
        return await handler(host, event)

    async def close(self, host):
        if getattr(host, "skin_library", None) is not None:
            await host.skin_library.manager.close()
        if getattr(host, "_fissure_watch", None) is not None:
            await loadout_compare.close_compare(host)

    def push_restriction(self, host, umo: str) -> str | None:
        """Check the live adapter on every operation, including dispatch of saved notifications."""
        if not _profile_allows_push(host, umo):
            return "push.profile_unavailable"
        reason = _channel_restriction(host, umo)
        if reason == "push.replies_only":
            return reason
        return self.notification_pause(host) or reason

    def notification_pause(self, host) -> str | None:
        """Installations with a separate operator switch may pause, never bypass the channel gate."""
        return None

    def allow_push(self, host, umo):
        return self.push_restriction(host, umo) is None


def select():
    root = __package__.rpartition(".")[0]
    module = ".".join(part for part in (root, PROFILE.shell, "bundle") if part)
    return import_module(module).Bundle()
