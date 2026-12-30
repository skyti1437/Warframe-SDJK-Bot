# -*- coding: utf-8 -*-
"""日志出口（AstrBot 插件规范：日志器只能从 ``astrbot.api.logger`` 获取）。

规范要求插件**不得**自行创建日志器（标准库 logging 模块的 getLogger），
日志统一走 AstrBot 提供的日志器（``main.py`` 同样如此）。本模块把这件事
收敛到一处，core 各模块从这里导入，避免每处各写一遍。

脱离 AstrBot 运行时（离线单元测试、独立脚本）退化为静默日志。第三方 HTTPX
过滤器只注册到依赖自身已有的日志器。
"""

from __future__ import annotations

from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
import sys
from threading import Lock, get_ident

try:
    from astrbot.api import logger
except ImportError:  # pragma: no cover - 仅在无 astrbot 环境（离线测试/脚本）触发

    class _SilentLogger:
        """与 astrbot.api.logger 同接口的最小子集：丢弃日志。"""

        def debug(self, *args, **kwargs) -> None: ...

        def info(self, *args, **kwargs) -> None: ...

        def warning(self, *args, **kwargs) -> None: ...

        def warn(self, *args, **kwargs) -> None: ...

        def error(self, *args, **kwargs) -> None: ...

        def critical(self, *args, **kwargs) -> None: ...

        def exception(self, *args, **kwargs) -> None: ...

        def log(self, *args, **kwargs) -> None: ...

    logger = _SilentLogger()


class ProfileLogger:
    """One prefix, no new handlers. Keep lazy arguments and privacy filters intact."""

    def __init__(self, sink, prefix):
        self._sink = sink
        self._prefix = "[" + prefix + "] "

    def __getattr__(self, name):
        target = getattr(self._sink, name)
        if name not in {
            "debug",
            "info",
            "warning",
            "warn",
            "error",
            "critical",
            "exception",
            "log",
        }:
            return target

        if name == "log":

            def write(level, msg, *args, **kwargs):
                return target(level, self._prefix + str(msg), *args, **kwargs)
        else:

            def write(msg, *args, **kwargs):
                return target(self._prefix + str(msg), *args, **kwargs)

        return write


if __package__:
    try:
        from .profile import PROFILE
    except (FileNotFoundError, ModuleNotFoundError):
        # Standalone data maintenance scripts may copy this module without a plugin.
        pass
    else:
        logger = ProfileLogger(logger, PROFILE.log_prefix)


def mask_id(s: str) -> str:
    """会话 / 用户标识打码：保留前 2 位与后 2 位（``123456789`` → ``12*****89``）。"""
    s = str(s or "")
    if len(s) <= 4:
        return "*" * len(s)
    return s[:2] + "*" * (len(s) - 4) + s[-2:]


def mask_umo(umo: str) -> str:
    """为日志和面板遮盖 ``平台:消息类型:会话号`` 的会话号部分。"""
    parts = str(umo or "").split(":", 2)
    if len(parts) >= 3:
        return ":".join(parts[:-1] + [mask_id(parts[-1])])
    return mask_id(umo)


def mask_in_text(text: object, umo: str) -> str:
    """把一段文本（通常是异常原文）里出现的该会话完整标识与会话号替换成打码形式。

    适配器可能在发送异常中写入目标会话号。日志记录和面板展示前一并遮盖。
    """
    s = str(text)
    umo = str(umo or "")
    if not umo:
        return s
    s = s.replace(umo, mask_umo(umo))
    sid = umo.split(":", 2)[-1]
    if len(sid) >= 5:  # 太短的号（测试桩 / 非 QQ）替换易误伤正文，不动
        s = s.replace(sid, mask_id(sid))
    return s


class _RedactedProxyAuth(tuple):
    def __repr__(self):
        return "<redacted>"


async def redact_httpcore_trace(event, info):
    """遮盖 HTTPcore 调试日志中的代理认证与响应原文。"""
    # HTTPcore 在回调后记录参数，代理握手仍会解包同一认证元组。
    if event.endswith(".started"):
        if isinstance(auth := info.get("auth"), tuple):
            info["auth"] = _RedactedProxyAuth(auth)
    else:
        info.clear()


def _request_log_owner():
    import asyncio

    try:
        return asyncio.current_task() or get_ident()
    except RuntimeError:
        return get_ident()


_HTTPX_INFO_LEVEL = 20


class _HTTPXRequestLogFilter:
    def __init__(self):
        self.name = "httpx"
        self.owner = ContextVar("warframe_httpx_request_log_owner", default=None)
        self.lock = Lock()
        self.users = 0

    def filter(self, record):
        owner = self.owner.get()
        return not (
            owner is not None
            and record.name == "httpx"
            and record.levelno == _HTTPX_INFO_LEVEL
            and isinstance(record.msg, str)
            and record.msg.startswith("HTTP Request: ")
            and owner == _request_log_owner()
        )


_httpx_request_log_filter = _HTTPXRequestLogFilter()


def _existing_httpx_logger():
    httpx_mod = sys.modules.get("httpx")
    client_mod = getattr(httpx_mod, "_client", None) if httpx_mod is not None else None
    candidate = getattr(client_mod, "logger", None) if client_mod is not None else None
    if callable(getattr(candidate, "addFilter", None)) and callable(
        getattr(candidate, "removeFilter", None)
    ):
        return candidate
    return None


@contextmanager
def suppress_httpx_request_log():
    """仅关闭当前任务范围内含 URL 的 HTTPX 请求日志。"""
    httpx_logger = _existing_httpx_logger()
    if httpx_logger is None:
        yield
        return
    request_filter = _httpx_request_log_filter
    with request_filter.lock:
        if not request_filter.users:
            httpx_logger.addFilter(request_filter)
        request_filter.users += 1
    token = request_filter.owner.set(_request_log_owner())
    try:
        yield
    finally:
        request_filter.owner.reset(token)
        with request_filter.lock:
            request_filter.users -= 1
            if not request_filter.users:
                httpx_logger.removeFilter(request_filter)


@asynccontextmanager
async def private_httpx_stream(client, *args, **kwargs):
    with suppress_httpx_request_log():
        async with client.stream(*args, **kwargs) as response:
            yield response


__all__ = [
    "logger",
    "mask_id",
    "mask_umo",
    "mask_in_text",
    "private_httpx_stream",
    "redact_httpcore_trace",
    "suppress_httpx_request_log",
]
