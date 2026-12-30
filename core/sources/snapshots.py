"""本地快照的读取、原子写入与版本校验。"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import re
import time
import threading
from pathlib import Path

from .. import paths
from ..logging_compat import logger
from ..store import finish_write, write_json_atomic

from .endpoints import RANKS_NAME, RIVEN_RT_NAME
from .errors import WarframeAPIError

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


class ReferenceTables:
    """只接收固定的公开目录和排期。每份表独立校验、合并下载，保留原始获取时间。"""

    def __init__(self, root: Path, client):
        self.root = root / "reference_cache"
        self.client = client
        self.entries = {}
        self.jobs = {}
        self.retry_after = {}
        self.locks = {}

    @staticmethod
    def _encode(name, stamp, data):
        return json.dumps(
            [name, stamp, data], ensure_ascii=False, separators=(",", ":"), allow_nan=False
        )

    def _read(self, name, validate):
        path = self.root / (name + ".json")
        try:
            if (
                self.root.is_symlink()
                or path.is_symlink()
                or not path.is_file()
                or path.stat().st_size > 32 * 1024 * 1024
            ):
                return None
            doc = json.loads(path.read_bytes())
            stamp, data = doc["saved"], doc["data"]
            if (
                type(stamp) not in (float, int)
                or not math.isfinite(stamp)
                or not 0 < stamp <= time.time()
            ):
                return None
            encoded = self._encode(name, stamp, data)
            if doc["sha256"] != hashlib.sha256(encoded.encode()).hexdigest():
                return None
            validate(data)
            return stamp, data
        except (
            OSError,
            KeyError,
            IndexError,
            OverflowError,
            ValueError,
            TypeError,
            RecursionError,
            WarframeAPIError,
        ):
            return None

    def _write(self, name, stamp, data):
        if self.root.is_symlink():
            return False
        digest = hashlib.sha256(self._encode(name, stamp, data).encode()).hexdigest()
        return self.client._save_json_file(
            self.root / (name + ".json"),
            {"saved": stamp, "sha256": digest, "data": data},
        )

    async def _download(self, name, fetch, validate, usable):
        data = await fetch()
        validate(data)
        stamp = time.time()
        if not usable(data, stamp):
            raise WarframeAPIError("排期未覆盖当前时刻")
        self.client._ensure_open()
        try:
            saved = await finish_write(asyncio.to_thread(self._write, name, stamp, data))
        except (OSError, TypeError, ValueError, RecursionError):
            saved = False
        self.client._ensure_open()
        if not saved:
            logger.warning("本地数据表未能保存，暂用内存副本：%s", name)
        self.entries[name] = stamp, data
        self.retry_after.pop(name, None)
        return data

    def _finished(self, name, task):
        if self.jobs.get(name) is task:
            self.jobs.pop(name, None)
        if not task.cancelled() and (exc := task.exception()):
            self.retry_after[name] = time.monotonic() + 300
            logger.warning("数据表刷新失败：%s（%s）", name, type(exc).__name__)

    async def get(
        self,
        name,
        ttl,
        fetch,
        validate,
        *,
        force=False,
        usable=lambda data, now: True,
        max_age=None,
    ):
        """正常命中不联网。到期后仍可用的表先返回，后台只有一个刷新任务。"""
        if not re.fullmatch(r"[a-z0-9_-]{1,96}", name):
            raise ValueError("无效表名")
        self.client._ensure_open()
        if name not in self.entries:
            async with self.locks.setdefault(name, asyncio.Lock()):
                if name not in self.entries:
                    self.entries[name] = await asyncio.to_thread(self._read, name, validate)
        self.client._ensure_open()
        entry = self.entries[name]
        now = time.time()
        use_old = False
        if entry and not force:
            saved, data = entry
            age = now - saved
            use_old = 0 <= age < (max_age or ttl * 4) and usable(data, now)
            if use_old and age < ttl:
                return data
        job = self.jobs.get(name)
        if job is None:
            # 仅在可继续提供旧表时延后刷新。首次取表失败或已越过排期末尾需允许重试。
            if use_old and time.monotonic() < self.retry_after.get(name, 0):
                return data
            job = asyncio.create_task(self._download(name, fetch, validate, usable))
            self.jobs[name] = job
            job.add_done_callback(lambda t: self._finished(name, t))
        if use_old:
            return data
        return await asyncio.shield(job)
