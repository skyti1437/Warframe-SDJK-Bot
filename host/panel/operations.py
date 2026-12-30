"""面板请求错误、任务取消和配置持久化。"""

from __future__ import annotations

import asyncio
from pathlib import Path


def cancel_background_task(task: asyncio.Future) -> None:
    """请求取消，并记录 Python 3.10 无法从 Task 查询的状态。"""
    if task.cancel() and isinstance(task, asyncio.Task):
        task._wf_cancel_requested = True


# ---------------------------------------------------------------------------
# 依赖与资源（2026-10-16 维护者要求：面板里能下载需要的依赖）
# ---------------------------------------------------------------------------
PLUGIN_ROOT = Path(__file__).resolve().parents[2]


class _PanelInputError(ValueError):
    """请求体或字段类型与面板协议不符。"""


def _panel_diagnostic(exc: Exception) -> str:
    status = getattr(getattr(exc, "response", None), "status_code", None)
    name = type(exc).__name__
    return f"{name}（HTTP {status}）" if type(status) is int and 400 <= status < 600 else name


def _panel_error(
    code: str,
    message: str | None = None,
    *,
    params: dict | None = None,
    status: str | None = "error",
    message_key: str | None = None,
    **extra,
) -> dict:
    return {
        **({"status": status} if status is not None else {}),
        "code": code,
        "params": params or {},
        **({"message": message} if message is not None else {}),
        **({"message_key": message_key} if message_key else {}),
        **extra,
    }


def _write_config_changes(conf, changes: dict) -> None:
    """保存失败时回滚宿主配置对象中的本次改动。"""
    previous = {key: conf[key] for key in changes if key in conf}
    try:
        conf.update(changes)
        conf.save_config()
    except Exception:
        for key in changes:
            if key in previous:
                conf[key] = previous[key]
            else:
                conf.pop(key, None)
        raise


class _PanelClosed(Exception):
    """请求在等候资源期间遇到面板停用。"""
