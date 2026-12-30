"""后台任务的进度、回执与运行环境。"""

from __future__ import annotations

import asyncio
import time

if __package__ == "host.tasks":
    from core import paths as core_paths
    from core.sources.endpoints import RANKS_NAME
    from core.display_time import parse_iso
    from core.logging_compat import logger
    from core.parser import BEIJING_TZ
else:
    from ...core import paths as core_paths
    from ...core.sources.endpoints import RANKS_NAME
    from ...core.display_time import parse_iso
    from ...core.logging_compat import logger
    from ...core.parser import BEIJING_TZ

__all__ = ("TaskState", "RANKS_NAME", "core_paths", "logger", "BEIJING_TZ", "parse_iso")


class TaskState:
    def _note_background(self, name: str, state: str, detail: str = "", delay=None):
        """本进程任务状态；正常检查不等同于采用新数据，时间只在实际执行时推进。"""
        if not hasattr(self, "_background_status"):
            self._background_status = {}
        now = time.time()
        row = dict(self._background_status.get(name) or {})
        row["state"] = state
        if state == "running":
            row.update(last_attempt=now, next_run=None)
        elif state == "cancelled":
            # 取消只停止下一次调度，保留上一次检查结果和故障原因。
            row["next_run"] = None
        elif state in ("ok", "degraded", "error", "skipped"):
            row["last_started"] = row.get("last_attempt")
            row.update(result=state, last_finished=now, detail=detail[:180], next_run=None)
            row["state"] = "completed"
            if state == "ok":
                row["last_success"] = now
            elif state in ("degraded", "error"):
                row.update(last_error=detail[:180], last_error_at=now)
        if delay is not None:
            row["next_run"] = now + max(0, delay)
        self._background_status[name] = row

    async def _background_sleep(self, name: str, seconds: float):
        self._note_background(name, "waiting", delay=seconds)
        try:
            await asyncio.sleep(seconds)
        except asyncio.CancelledError:
            # 在异常处理分支内等待重试时，外层的同级 except 不会再捕获取消。
            self._note_background(name, "cancelled")
            raise

    @staticmethod
    def _refresh_outcome(result) -> tuple[str, str]:
        """汇总实际刷新返回值，不把吞掉错误后正常返回当作数据更新成功。"""
        if not isinstance(result, dict):
            return "ok", "检查流程结束"
        if not result:
            return "skipped", "本次没有刷新结果"

        def good(v):
            return str(v) == "fresh" or str(v).startswith("refreshed")

        failed = [str(k) for k, v in result.items() if not good(v)]
        if failed:
            return "degraded", "未更新或不可用：" + "、".join(failed)
        return "ok", "已采用新数据" if any(
            str(v).startswith("refreshed") for v in result.values()
        ) else "本地数据仍有效"
