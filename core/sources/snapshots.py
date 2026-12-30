"""本地快照的读取、原子写入与版本校验。"""

from __future__ import annotations

import asyncio
import json
import threading
from pathlib import Path

from .. import paths
from ..logging_compat import logger
from ..store import finish_write, write_json_atomic

from .endpoints import RANKS_NAME, RIVEN_RT_NAME

_SNAPSHOT_REPLACE_LOCK = threading.Lock()


class SnapshotStore:
    # ------------------------------------------------------------------
    # 价格排行落盘（全量后台爬取）+ DE 官方紫卡周报
    # ------------------------------------------------------------------
    @staticmethod
    def _load_json_file(path) -> dict:
        try:
            return json.loads(Path(path).read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - 缺文件/坏文件都当空数据处理
            return {}

    def _save_json_file(self, path, payload) -> bool:
        """落盘；失败不抛（不影响本次查询），返回 False 让关心的调用方（如价格榜单）记状态。"""

        def replace(tmp, target):
            with _SNAPSHOT_REPLACE_LOCK:
                self._ensure_open()
                tmp.replace(target)

        try:
            write_json_atomic(Path(path), payload, indent=1, replace=replace)
            return True
        except (OSError, ValueError, TypeError) as exc:
            logger.warning("快照 %s 写入失败：%s", Path(path).name, type(exc).__name__)
            return False

    def _load_snapshot(self, name):
        data = self._load_json_file(paths.read_path(name))
        if not isinstance(data, dict):
            return {}
        if name in (RANKS_NAME, RIVEN_RT_NAME) and data:
            rows = data.get("rows") or {}
            if not isinstance(rows, dict):
                data.update(rows={}, cursor=0)
            elif any(not isinstance(row, dict) for row in rows.values()):
                data["rows"] = {slug: row for slug, row in rows.items() if isinstance(row, dict)}
                data["cursor"] = 0
            for field in ("cursor", "done", "total"):
                if field in data:
                    try:
                        data[field] = max(0, int(data[field]))
                    except (TypeError, ValueError, OverflowError):
                        data[field] = 0
            for field in ("retry", "round_failed", "invalid"):
                if field in data:
                    values = data[field]
                    data[field] = (
                        [v for v in values if isinstance(v, str)]
                        if isinstance(values, list)
                        else []
                    )
        return data

    async def _read_snapshot(self, name):
        return await asyncio.to_thread(self._load_snapshot, name)

    async def _write_snapshot(self, name, data):
        self._ensure_open()
        return await finish_write(
            asyncio.to_thread(self._save_json_file, paths.run_dir() / name, data)
        )
