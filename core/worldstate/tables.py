"""多语言静态表、热更新与派生索引。"""

from __future__ import annotations

import json
import sys
import threading
from functools import lru_cache, wraps
from pathlib import Path
from typing import Any

from .. import i18n, paths


DATA_DIR = paths.PKG_DATA / "de"

# ---------------------------------------------------------------------------
# 静态数据表（进程级缓存）
# ---------------------------------------------------------------------------


# v1.3.1 国际服英文：同一张逻辑表的英文版文件。值为 None 表示英文模式下该表不用
# （中文补充表 / 以英文为键的「英→中」对照表，查不到时代码会回落到英文原文）。
_EN_TABLE = {
    "languages_zh.json": "languages_en.json",
    "nodes_zh.json": "nodes_en.json",
    "mission_types_zh.json": "mission_types_en.json",
    "challenges_zh.json": "challenges_en.json",
    "bounty_jobs_zh.json": "bounty_jobs_en.json",
    "name_zh.json": "name_en.json",
    "factionsData.json": "factionsData_en.json",
    "zh_ext.json": None,
    "name_zh_wfcd.json": None,
    "events_zh.json": None,
    "conclave_zh.json": None,
    "nightwave_zh.json": None,
}


def _load(name: str) -> Any:
    """按当前显示语言取静态表：英文模式下换成同一逻辑表的英文版（见 ``_EN_TABLE``）。"""
    if i18n.is_en() and name in _EN_TABLE:
        en_name = _EN_TABLE[name]
        return _load_file(en_name) if en_name else {}
    return _load_file(name)


_PATH_TABLES = frozenset({"languages_zh.json", "languages_en.json", "name_zh.json", "name_en.json"})


@lru_cache(maxsize=None)
def _file_reader(name: str):
    # 每个文件只保留当前一代。四张大表共用路径字符串，译文仍各自独立。
    lock = threading.Lock()

    @lru_cache(maxsize=1)
    def cached(path: Path, stamp):
        try:
            table = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if name in _PATH_TABLES:
            return (
                {sys.intern(key): value for key, value in table.items()}
                if isinstance(table, dict)
                else {}
            )
        return table

    def read(path, stamp):
        with lock:
            return cached(path, stamp)

    return read


def _table_version(name, root):
    if name not in _PATH_TABLES:
        return name, DATA_DIR / name, None
    path = paths.read_path(f"de/{name}", root=root)
    try:
        stat = path.stat()
    except OSError:
        return name, path, None
    return name, path, (stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_size)


def _load_file(name: str) -> Any:
    """静态表分别缓存，中英文路径表按实际文件和版本热更新。"""
    _, path, stamp = _table_version(name, paths.run_dir())
    return _file_reader(name)(path, stamp)


_load_file.cache_clear = _load.cache_clear = _file_reader.cache_clear

_load_file.cache_info = _load.cache_info = _file_reader.cache_info


def path_table_index(*names: str, localized: bool = False):
    """双语反查与卡面索引跟随源文件换代，逻辑表另按当前显示语言选源。"""

    def decorate(build):
        lock = threading.Lock()

        @lru_cache(maxsize=2 if localized else 1)
        def cached(versions):
            return build(*(_file_reader(name)(path, stamp) for name, path, stamp in versions))

        @wraps(build)
        def get():
            selected = (_EN_TABLE.get(n, n) for n in names) if localized and i18n.is_en() else names
            with lock:
                root = paths.run_dir()
                return cached(tuple(_table_version(n, root) for n in selected if n))

        def clear():
            with lock:
                cached.cache_clear()

        get.cache_clear, get.cache_info = clear, cached.cache_info
        return get

    return decorate
