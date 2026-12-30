# -*- coding: utf-8 -*-
"""加载/刷新路径健壮性（python3 tests/test_load_resilience.py）

来源：2026-09-25 服务器面板「加载失败 (1)：No module named 'core'」事故 ——
从市场安装 v1.0.7 时，**新 main.py 已落地、core/render.py 还是旧的**
（新 main 要 `migrate_legacy_user_fonts`，旧 render 没有）→ 第一步 ImportError
→ `except ImportError` 兼容分支再去 `from core import ...` → 抛出的就变成
「No module named 'core'」。**真错误被兜底伪装成"模块结构坏了"**，面板与日志
第一眼全被误导（实际插件随后自己恢复、一直在服务）。

这里钉住三件事：
1. 兼容分支只在**非包上下文**（离线脚本）才回退，包内失败必须原样抛出；
2. 后台检查点对齐到 **XX:05 UTC**（换轮都在 00:00 UTC，旧 sleep(6h) 最坏等 6h）；
3. 社区快照有**独立的 30 分钟轻轮询**（FS 关闭/不可达的用户才走它）。
"""

from __future__ import annotations

import importlib
import ast
import inspect
from unittest.mock import patch
import asyncio
import re
import sys
import tempfile
import textwrap
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
MAIN = (ROOT / "main.py").read_text(encoding="utf-8")

FAILED: list[str] = []


def check(name: str, cond: bool, detail: str = ""):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  -> {detail}" if detail and not cond else ""))
    if not cond:
        FAILED.append(name)


# ---------------------------------------------------------------------------
# 1. 兼容分支：只在非包上下文回退
# ---------------------------------------------------------------------------
GUARDED = {
    "main.py": ("except ImportError as _imp_err:", "import core 相关"),
    "core/damage_calc.py": None,
    "core/wiki_intro.py": None,
}
for rel in GUARDED:
    src = (ROOT / rel).read_text(encoding="utf-8")
    # 「except ImportError」之后（允许中间有注释/空行）出现 `if __package__:` + `raise`
    # 注：不要求 except 行以冒号结尾 —— 行尾可能跟着 `# pragma: no cover`，
    #     里面那个冒号会让贪婪匹配回溯失败（实测踩到）。
    ok = bool(
        re.search(r"except ImportError[^\n]*\n(?:[^\n]*\n){0,12}?\s+if __package__:\n\s+raise", src)
    )
    check(
        f"★ {rel}：包内 ImportError 原样抛出（不再被兜底掩盖）",
        ok,
        "未找到 `if __package__: raise` 守卫",
    )

# 取数包已完全使用相对导入。可选依赖缺失可以降级，但业务模块的导入错误应直接抛出。
_client_paths = [ROOT / "core/api_client.py", *sorted((ROOT / "core/sources").glob("*.py"))]
_hidden_imports = []
for _path in _client_paths:
    for _block in ast.walk(ast.parse(_path.read_text(encoding="utf-8"))):
        if isinstance(_block, ast.Try) and any(
            isinstance(n, ast.ImportFrom) and n.level
            for statement in _block.body
            for n in ast.walk(statement)
        ):
            for handler in _block.handlers:
                if handler.type is None or any(
                    isinstance(n, ast.Name) and n.id in {"ImportError", "ModuleNotFoundError"}
                    for n in ast.walk(handler.type)
                ):
                    _hidden_imports.append((_path.name, _block.lineno))
check("客户端和各来源不掩盖业务模块的导入错误", not _hidden_imports, str(_hidden_imports))

# 行为验证：一个模拟「包内导入失败」的临时包，必须抛出**真错误**
with tempfile.TemporaryDirectory() as tmp:
    pkg = Path(tmp) / "tmppkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "guarded.py").write_text(
        textwrap.dedent("""
        try:
            from .missing_module import NEEDED   # 模拟「新代码要的东西还没落地」
        except ImportError:
            if __package__:
                raise
            NEEDED = "fallback"
    """),
        encoding="utf-8",
    )
    sys.path.insert(0, tmp)
    try:
        importlib.import_module("tmppkg.guarded")
        check("★ 行为：包内导入失败必须抛真错误（提到缺的那个模块）", False, "竟然导入成功了")
    except ImportError as exc:
        check(
            "★ 行为：包内导入失败必须抛真错误（提到缺的那个模块）",
            "missing_module" in str(exc),
            str(exc),
        )
    finally:
        sys.path.remove(tmp)
        for m in [k for k in sys.modules if k.startswith("tmppkg")]:
            del sys.modules[m]

check(
    "★ 行为：非包上下文（__package__ 为空）仍可回退",
    bool(re.search(r"if __package__:\n\s+raise\n\s+(import|from) ", MAIN)),
    "main.py 的兜底导入不见了",
)

# ---------------------------------------------------------------------------
# 2. 检查点对齐 XX:05 UTC（换轮 00:00 UTC → 最坏 6h 变 ~5min）
# ---------------------------------------------------------------------------
sys.path.insert(0, str(ROOT))
from host.tasks import SourceTasks, runtime, snapshots  # noqa: E402

_functions = {
    n.name: n
    for n in ast.walk(ast.parse(inspect.getsource(snapshots)))
    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
}
_valence = _functions["_valence_autoloop"]
_aligned_call = ast.parse(
    'self._background_sleep("valence", self._secs_to_aligned_tick())', mode="eval"
).body
_aligned = [
    n
    for n in ast.walk(_valence)
    if isinstance(n, ast.Await) and ast.dump(n.value) == ast.dump(_aligned_call)
]
_raw_sleeps = [
    n
    for n in ast.walk(_valence)
    if isinstance(n, ast.Call)
    and ast.dump(n.func) == ast.dump(ast.parse("asyncio.sleep", mode="eval").body)
]
check("★ 主循环用带对齐间隔的状态包装，不裸等6小时", bool(_aligned) and not _raw_sleeps)
check(
    "对齐助手有步长/分钟/抖动三个参数（抖动防扎堆）",
    [a.arg for a in _functions["_secs_to_aligned_tick"].args.args]
    == ["step_hours", "minute", "jitter_min"]
    and [ast.literal_eval(v) for v in _functions["_secs_to_aligned_tick"].args.defaults]
    == [6, 5, 15],
)
check(
    "源刷新主循环统一使用对齐间隔，不以前置FS探活分流",
    len(_aligned) == 1
    and not any(
        isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and n.func.attr == "_flare_phase"
        for n in ast.walk(_valence)
    ),
    str(len(_aligned)),
)

# ---------------------------------------------------------------------------
# 3. 社区快照独立轻轮询（所有传输配置均可更新）
# ---------------------------------------------------------------------------
check(
    "★ 它是被 create_task 起的（否则永不运行）",
    "asyncio.create_task(self._community_autoloop())" in MAIN,
)


async def _poll_behavior():
    logs = []
    recorder = SimpleNamespace(warning=lambda *a: logs.append(a), info=lambda *a: None)

    class Harness:
        def __init__(self, phase, rounds=1, fail=False):
            self.phase, self.rounds, self.fail = phase, rounds, fail
            self.delays, self.refreshes, self.static, self.records = [], 0, 0, []

        async def _background_sleep(self, name, seconds):
            self.delays.append((name, seconds))
            if len(self.delays) > self.rounds:
                raise asyncio.CancelledError

        def _note_background(self, *args):
            self.records.append(args)

        async def _flare_phase(self):
            return self.phase

        async def _refresh_from_community(self):
            self.refreshes += 1
            if self.fail:
                raise RuntimeError("fixture error")
            return {"rotation": "fresh"}

        async def _refresh_static_community(self):
            self.static += 1
            return {"static": "fresh"}

        def _refresh_outcome(self, results):
            return "ok", "fixture"

    async def run(phase, rounds=1, fail=False):
        obj = Harness(phase, rounds, fail)
        try:
            with patch.object(snapshots, "logger", recorder):
                await SourceTasks._community_autoloop(obj)
        except asyncio.CancelledError:
            pass
        return obj

    off, absent, ready = await run("off"), await run("absent"), await run("ready", 6)
    check(
        "★ 有独立的社区轻轮询，正常间隔保持30分钟",
        all(delay == ("community", 1800) for obj in (off, absent, ready) for delay in obj.delays),
    )
    check(
        "★ FS关闭/不可达/ready均读社区轮换，fresh由业务入口短路",
        off.refreshes == absent.refreshes == 1 and ready.refreshes == 6,
    )
    check("FS ready时仍每6轮检查静态社区数据", ready.static == 1)
    failed = await run("off", fail=True)
    check(
        "轻轮询失败记状态并静默60秒重试，不向群告警",
        failed.delays == [("community", 1800), ("community", 60)]
        and any(row[:2] == ("community", "error") for row in failed.records)
        and not logs,
    )

    # 实际状态包装必须把传入间隔原样交给sleep，不能仅改记录而破坏调度。
    delegated, states = [], []

    async def sleep(seconds):
        delegated.append(seconds)

    obj = SimpleNamespace(_note_background=lambda *a, **kw: states.append((a, kw)))
    with patch.object(runtime, "asyncio", SimpleNamespace(sleep=sleep)):
        await SourceTasks._background_sleep(obj, "valence", 731.5)
    check(
        "状态包装保留对齐助手传入的真实间隔",
        delegated == [731.5] and states == [(("valence", "waiting"), {"delay": 731.5})],
    )


asyncio.run(_poll_behavior())


# ---------------------------------------------------------------------------
# 4. 一致性：三个 refresh 出口名对得上（消费侧/发布侧共用词表）
# ---------------------------------------------------------------------------
async def check_community_missing():
    from unittest.mock import AsyncMock
    from core import paths
    from core.api_client import WarframeClient

    old = paths._RUN
    with tempfile.TemporaryDirectory() as folder:
        client = WarframeClient(flare_enabled=False)
        try:
            paths.set_run_dir(folder)
            client._community_json = AsyncMock(return_value=None)
            client.fetch_wiki_source = AsyncMock(side_effect=AssertionError("no wiki"))
            result = await client.refresh_valence(community_only=True, force=True)
            check("社区源缺失时返回 no-community", result == "no-community", repr(result))
            client._community_json.assert_awaited_once()
            client.fetch_wiki_source.assert_not_awaited()
        finally:
            await client.close()
            paths.set_run_dir(old)


sys.path.insert(0, str(ROOT))
asyncio.run(check_community_missing())
# 刷新状态和日志由 test_community_snapshot.py 驱动真实任务验证。

print()
# ---------------------------------------------------------------------------
# ★ 2026-09-26 新增守卫：**函数体内的绝对导入 `core.*` 必须位于 `except ImportError` 分支**
#   事故：服务器以**包成员**加载（`data.plugins.astrbot_plugin_warframe.main`）⇒ `core` 不可解析；
#   `main.py` 里函数内裸 `from core.parser import TIER_CN` 直接 `No module named 'core'`
#   ⇒ **遗物全套指令（出库/入库/列表/单查）全炸**（2026-09-26 17:02:45 线上实测）。
#   用 AST 精确判定（缩进启发式不可靠）：函数体内的 core.* 导入只允许出现在
#   `except ImportError:` 分支里（即 try 里先 `from .core...`、失败再回落绝对导入）。
# ---------------------------------------------------------------------------
import ast as _ast2  # noqa: E402

_bad2: list[str] = []
_FUNCS = (_ast2.FunctionDef, _ast2.AsyncFunctionDef)
for _f in (
    [ROOT / "main.py"]
    + sorted((ROOT / "core").rglob("*.py"))
    + sorted((ROOT / "host").rglob("*.py"))
):
    try:
        _tree = _ast2.parse(_f.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        continue
    for _fn in [n for n in _ast2.walk(_tree) if isinstance(n, _FUNCS)]:
        # 该函数内：相对形式（from .core...）的 (module, names) 集合
        _rel: set = set()
        _abs: list = []
        for _n in _ast2.walk(_fn):
            # 2026-09-29 D7：相对导入（level>0）一律收集——core/commands 子包内的
            # 正确相对形态 `..parser` 的 module 不含 "core" 前缀；绝对侧仍只认 core.*
            if isinstance(_n, _ast2.ImportFrom) and (
                _n.level > 0 or (_n.module or "").split(".")[0] == "core"
            ):
                _key = (_n.module, tuple(sorted(_a.name for _a in _n.names)))
                if _n.level > 0:
                    _rel.add(_key)
                else:
                    _abs.append((_n.lineno, _key))
            elif isinstance(_n, _ast2.Import):
                for _a in _n.names:
                    if _a.name.split(".")[0] != "core":
                        continue
                    _key = (None, (_a.name,))
                    if _a.name.startswith("."):
                        _rel.add(_key)
                    else:
                        _abs.append((_n.lineno, _key))

        # 函数体内的**绝对**导入必须有同形相对导入兜底（try/except ImportError 双分支）
        # 2026-09-29 D7：配对键规范化——去掉 module 的前导 "core." 再比较。
        # 原 main.py 场景相对形态是 `.core.parser`（module 字面即含 core.），
        # core/commands 子包内的正确相对形态是 `..parser`（module 无 core. 前缀）；
        # 规范化后两种形态与绝对 `core.parser` 同键，护栏语义（防裸绝对导入）不变。
        def _norm_key(k):
            mod, names = k
            if mod == "core":
                mod = ""
            elif mod and mod.startswith("core."):
                mod = mod[len("core.") :]
            return (mod or "", names)

        _rel_norm = {_norm_key(k) for k in _rel}
        for _lineno, _key in _abs:
            if _norm_key(_key) not in _rel_norm:
                _bad2.append(
                    f"{_f.relative_to(ROOT)}:{_lineno} {_key[0] or 'import'} {','.join(_key[1])}"
                )

check("★ 函数内绝对导入 core.* 均带相对导入兜底（0 个裸导入）", not _bad2, "; ".join(_bad2[:5]))

# ---------------------------------------------------------------------------
# ★ 2026-09-26：遗物用法串抽常量（RELIC_USAGE）—— 防两处各写一份漂移
# 2026-09-29 D5：RELIC_USAGE 与 _h_relic 随遗物域迁 core/commands/relic.py
# ---------------------------------------------------------------------------
_src_main = (ROOT / "core" / "commands" / "relic.py").read_text(encoding="utf-8")
_tree_main = _ast2.parse(_src_main)
check(
    "★ RELIC_USAGE 是模块级常量",
    any(
        isinstance(n, _ast2.Assign)
        and any(getattr(x, "id", "") == "RELIC_USAGE" for x in n.targets)
        for n in _tree_main.body
    ),
)
_hard = [
    s.value
    for f in _ast2.walk(_tree_main)
    if isinstance(f, _ast2.FunctionDef) and f.name == "_h_relic"
    for s in _ast2.walk(f)
    if isinstance(s, _ast2.Constant) and isinstance(s.value, str) and "用法：遗物" in s.value
]
check("★ _h_relic 内不再硬编码「用法：遗物」", not _hard, str(_hard[:2]))
check(
    "全仓「用法：遗物」只剩常量一处",
    _src_main.count("用法：遗物") == 1,
    str(_src_main.count("用法：遗物")),
)
check("用法串不含非子集符号（alpha 类）", "α" not in _src_main.split("RELIC_USAGE = ")[1][:200])


def _partial_tempfile(opened):
    from contextlib import contextmanager
    from types import SimpleNamespace

    original = tempfile.NamedTemporaryFile

    @contextmanager
    def failing_file(*args, **kwargs):
        with original(*args, **kwargs) as stream:
            opened.append(stream)

            def partial_write(text):
                stream.write(text[:5])
                raise OSError("fixture disk full")

            yield SimpleNamespace(name=stream.name, write=partial_write)

    return failing_file


# 原子写故障注入只碰 tempdir；两种失败均须保留旧件、清理半成品，随后可恢复。
def _atomic_write_recovery():
    from unittest.mock import patch

    sys.path.insert(0, str(ROOT))
    from core.paths import atomic_write_text

    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "nested" / "state.json"
        atomic_write_text(target, '{"revision":1}')
        partial_file = _partial_tempfile([])

        for mode in ("partial-write", "replace"):
            hook = (
                patch("core.paths.tempfile.NamedTemporaryFile", partial_file)
                if mode == "partial-write"
                else patch.object(Path, "replace", side_effect=OSError("fixture replace denied"))
            )
            try:
                with hook:
                    atomic_write_text(target, '{"revision":2}')
                check(f"原子写 {mode} 故障原样抛出", False)
            except OSError as exc:
                check(f"原子写 {mode} 故障原样抛出", "fixture" in str(exc))
            check(
                f"原子写 {mode} 失败保留旧文件且清空临时件",
                target.read_text() == '{"revision":1}'
                and list(target.parent.iterdir()) == [target],
            )
        atomic_write_text(target, '{"revision":3}')
        check(
            "原子写两种失败后仍可完整提交新文件",
            target.read_text() == '{"revision":3}' and list(target.parent.iterdir()) == [target],
        )
        import os

        if os.name != "nt":
            import stat

            check(
                "原子写默认保持仅属主读写权限",
                stat.S_IMODE(target.stat().st_mode) == 0o600,
                oct(stat.S_IMODE(target.stat().st_mode)),
            )
            pub = Path(tmp) / "nested" / "public_cache.json"
            atomic_write_text(pub, '{"ok":true}', mode=0o644)
            check(
                "原子写显式指定 mode 时保留公开缓存可读权限",
                stat.S_IMODE(pub.stat().st_mode) == 0o644,
                oct(stat.S_IMODE(pub.stat().st_mode)),
            )


_atomic_write_recovery()


async def _json_store_failure_recovery():
    from unittest.mock import patch

    from core.store import JsonStore

    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "store.json"
        target.write_text('{"revision":1}')
        store = JsonStore(target)
        opened = []
        partial_file = _partial_tempfile(opened)

        for mode in ("partial-write", "fsync", "replace"):
            store._data = {"revision": 2}
            hooks = {
                "partial-write": patch("core.paths.tempfile.NamedTemporaryFile", partial_file),
                "fsync": patch("core.paths.os.fsync", side_effect=OSError("fixture fsync")),
                "replace": patch.object(Path, "replace", side_effect=OSError("fixture replace")),
            }
            try:
                with hooks[mode]:
                    await store.save()
                check(f"JsonStore {mode} 故障原样抛出", False)
            except OSError as exc:
                check(f"JsonStore {mode} 故障原样抛出", "fixture" in str(exc))
            check(
                f"JsonStore {mode} 失败保留旧文件、释放锁与文件并清理临时件",
                target.read_text() == '{"revision":1}'
                and not store._lock.locked()
                and all(fh.closed for fh in opened)
                and list(target.parent.iterdir()) == [target],
            )
            await asyncio.wait_for(store.save(), 2)
            check(
                f"JsonStore {mode} 失败后下次保存可恢复",
                JsonStore(target)._data == {"revision": 2}
                and list(target.parent.iterdir()) == [target],
            )
            target.write_text('{"revision":1}')


asyncio.run(_json_store_failure_recovery())


async def test_json_store_preserves_neighbor_tempfile():
    from core.store import JsonStore

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "settings.json"
        neighbor = path.with_suffix(".tmp")
        neighbor.write_bytes(b"reserved")
        store = JsonStore(path)
        store._data = {"enabled": True}
        await store.save()
        check(
            "JSON 存档只替换自己的临时件，保留同名旁文件",
            JsonStore(path)._data == {"enabled": True}
            and neighbor.exists()
            and neighbor.read_bytes() == b"reserved"
            and set(path.parent.iterdir()) == {path, neighbor},
        )


asyncio.run(test_json_store_preserves_neighbor_tempfile())


def _atomic_write_concurrent_private_files():
    import json
    import os
    import stat
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from core.paths import atomic_write_text
    from core.store import write_json_atomic

    if os.name != "posix":
        return
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        target = root / "state.json"
        untouched = root / "other.json"
        untouched.write_text("原内容", encoding="utf-8")
        stale_paths = (root / f".state.json.{os.getpid()}.tmp", target.with_suffix(".tmp"))
        for stale in stale_paths:
            stale.symlink_to(untouched)
        ready = Barrier(2)

        def publish(source, destination):
            assert stat.S_IMODE(source.stat().st_mode) == 0o600
            ready.wait(timeout=2)
            source.replace(destination)

        text = '{"source":"text"}'
        with ThreadPoolExecutor(max_workers=2) as executor:
            tasks = (
                executor.submit(atomic_write_text, target, text, replace=publish),
                executor.submit(write_json_atomic, target, {"source": "json"}, replace=publish),
            )
            for task in tasks:
                task.result(timeout=5)
        check(
            "并发原子写使用独立私密临时件，并保留旧名称的符号链接和旁路文件",
            json.loads(target.read_text(encoding="utf-8"))["source"] in {"text", "json"}
            and stat.S_IMODE(target.stat().st_mode) == 0o600
            and untouched.read_text(encoding="utf-8") == "原内容"
            and all(stale.is_symlink() for stale in stale_paths)
            and set(root.iterdir()) == {target, untouched, *stale_paths},
        )


_atomic_write_concurrent_private_files()


def _shared_json_singleflight():
    import os
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier, Event, Lock
    from unittest.mock import patch

    from core import paths

    class ObservedLock:
        def __init__(self):
            self.lock = Lock()
            self.waiting = Event()

        def __enter__(self):
            if self.lock.locked():
                self.waiting.set()
            self.lock.acquire()

        def __exit__(self, *args):
            self.lock.release()

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()  # 共享缓存和条带锁按真实路径选取。
        target = root / "shared.json"
        target.write_text('{"revision":1}')
        key = str(target)
        original_read = Path.read_text
        lock = ObservedLock()
        locks = list(paths._JSON_LOCKS)
        locks[hash(key) % len(locks)] = lock
        started = Event()
        reads = []

        def gated_read(path, *args, **kwargs):
            if path == target:
                reads.append(path)
                started.set()
                if not lock.waiting.wait(3):
                    raise AssertionError("没有观察到同文件冷读等待")
            return original_read(path, *args, **kwargs)

        try:
            with (
                patch.object(paths, "_JSON_LOCKS", tuple(locks)),
                patch.object(Path, "read_text", gated_read),
            ):
                with ThreadPoolExecutor(max_workers=2) as pool:
                    first = pool.submit(paths.load_json, target)
                    assert started.wait(3), "首个 JSON 冷读未开始"
                    second = pool.submit(paths.load_json, target)
                    a, b = first.result(timeout=5), second.result(timeout=5)
            check("共享 JSON 并发冷读只解析一次且返回同一对象", len(reads) == 1 and a is b)
            check("共享 JSON 热读保留对象身份", paths.load_json(target) is a)
            alias = root / "alias.json"
            alias.symlink_to(target)
            assert paths.load_json(alias) is a
            replacement = root / "replacement.json"
            replacement.write_text('{"revision":9}')
            stamp = target.stat()
            os.utime(replacement, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            alias.unlink()
            alias.symlink_to(replacement)
            assert paths.load_json(alias) is paths.load_json(replacement)
            assert paths.load_json(alias) != a

            # 分别独立触发 mtime 与 size 变化，避免其中一条失效判据被遗漏。
            st = target.stat()
            target.write_text('{"revision":2}')
            os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))
            updated = paths.load_json(target)
            check(
                "共享 JSON 同 size 改 mtime 后失效", updated == {"revision": 2} and updated is not a
            )
            st = target.stat()
            target.write_text('{"revision":300}')
            os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns))
            check("共享 JSON 同 mtime 改 size 后失效", paths.load_json(target) == {"revision": 300})

            # 先过期旧缓存，再注入读失败和解析失败；失败后必须跨线程可重试。
            for mode in ("read", "parse"):
                target.write_text('{"revision":4000}' if mode == "read" else '{"revision":bad!}')
                hook = (
                    patch.object(Path, "read_text", side_effect=OSError("fixture read failure"))
                    if mode == "read"
                    else patch.object(Path, "read_text", original_read)
                )
                with hook, ThreadPoolExecutor(max_workers=1) as pool:
                    check(
                        f"共享 JSON {mode} 失败返回空而非过期缓存",
                        pool.submit(paths.load_json, target).result(timeout=5) == {},
                    )
                st = target.stat()
                target.write_text('{"revision":5000}')
                os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns))
                with ThreadPoolExecutor(max_workers=1) as pool:
                    check(
                        f"共享 JSON {mode} 失败后释放锁且同元数据可恢复",
                        pool.submit(paths.load_json, target).result(timeout=5)
                        == {"revision": 5000},
                    )

            # 两个不同条带的文件必须能同时进入实际读取，不受全局耗时锁阻塞。
            other = next(
                root / f"other-{i}.json"
                for i in range(1000)
                if hash(str(root / f"other-{i}.json")) % len(paths._JSON_LOCKS)
                != hash(key) % len(paths._JSON_LOCKS)
            )
            other.write_text('{"other":1}')
            paths._JSON_CACHE.pop(key, None)
            rendezvous = Barrier(2)

            def parallel_read(path, *args, **kwargs):
                if path in (target, other):
                    rendezvous.wait(timeout=3)
                return original_read(path, *args, **kwargs)

            with (
                patch.object(Path, "read_text", parallel_read),
                ThreadPoolExecutor(max_workers=2) as pool,
            ):
                futures = [pool.submit(paths.load_json, p) for p in (target, other)]
                check("不同条带 JSON 可以并行读取", all(f.result(timeout=5) for f in futures))
            paths._JSON_CACHE.pop(str(other), None)
        finally:
            paths._JSON_CACHE.pop(key, None)


_shared_json_singleflight()


async def _damage_queues_keep_fast_commands_responsive():
    from unittest.mock import AsyncMock, patch

    from core import damage_calc, damage_engine, portable_riven
    from core.commands.wiki_misc import WikiMiscCommands
    from core.parser import parse

    with tempfile.TemporaryDirectory() as tmp:
        service = damage_engine.EngineService(Path(tmp))
        service.ensure_running = AsyncMock()
        service.ensure_portable = AsyncMock()
        host = SimpleNamespace(damage_engine=service, cfg={"damage_engine_mode": "simulation"})
        quick = WikiMiscCommands()
        weapon = damage_calc.find_weapon_exact("Braton Prime")
        spec, _ = damage_calc.parse_args(["Braton Prime", "对", "重机枪手"])
        spec["level"] = 100

        def fixed(level):
            return damage_engine.portable_damage_request(
                weapon["uniqueName"],
                "/Target",
                [],
                {**spec, "level": level},
                options={"incarnonChoices": {}, "slotPolarities": [None] * 8},
            )

        for kind, pool in (("simulations", service.simulations), ("replays", service.replays)):
            active = asyncio.Event()
            finish = asyncio.Event()
            arrivals = []
            timed_out = False

            async def compute(_cfg, endpoint, body, *, timeout=None):
                nonlocal timed_out
                assert endpoint == "/api/simulate"
                level = body["level"]
                arrivals.append(level)
                if level == 100:
                    active.set()
                    try:
                        await finish.wait()
                    except asyncio.CancelledError:
                        await finish.wait()
                        raise
                if level == 101 and not timed_out:
                    timed_out = True
                    raise damage_engine.EngineError("测试超时")
                return {
                    "dps": 20,
                    "kills": 2,
                    "incarnonChoices": {},
                    "engineFingerprint": damage_engine.PORTABLE_FINGERPRINT,
                    "buildLabel": damage_engine.PORTABLE_DATA,
                }

            async def run(level):
                if kind == "simulations":
                    result, _, _ = await damage_engine.simulate(
                        host, weapon, {**spec, "level": level}
                    )
                    return result["dps"]
                return (await portable_riven._mod_gains(service, 18764, fixed(level)))["full"]

            with (
                patch.object(damage_engine, "_request", compute),
                patch.object(damage_engine, "portable_request", compute),
                patch.object(
                    damage_engine,
                    "validate_fixed_replay",
                    return_value=({"windowDps": 20}, {"valid": True, "capacity": 0}),
                ),
            ):
                running = asyncio.create_task(run(100))
                waiting = cancelled = None
                try:
                    await asyncio.wait_for(active.wait(), 2)
                    waiting = asyncio.create_task(run(101))
                    cancelled = asyncio.create_task(run(102))
                    await asyncio.sleep(0)
                    cancelled.cancel()
                    await asyncio.gather(cancelled, return_exceptions=True)
                    running.cancel()
                    await asyncio.sleep(0)
                    reply = await asyncio.wait_for(
                        quick._h_damage(parse("伤害 空刃 对 重机枪手"), None, "pc"), 2
                    )
                    check(
                        f"{kind} 冷算和取消收尾期间，未装引擎的伤害指令立即显示安装引导",
                        reply.lines == [damage_engine.install_hint()]
                        and not running.done()
                        and pool.active == 1
                        and arrivals == [100],
                    )
                    finish.set()
                    await asyncio.gather(running, return_exceptions=True)
                    try:
                        await asyncio.wait_for(waiting, 2)
                    except damage_engine.EngineError as exc:
                        check(f"{kind} 超时返回明确错误", str(exc) == "测试超时")
                    else:
                        check(f"{kind} 超时返回明确错误", False)
                    first = await asyncio.wait_for(run(101), 2)
                    second = await asyncio.wait_for(run(101), 2)
                    expected_calls = [100, 101, 101] if kind == "replays" else [100, 101, 101, 101]
                    check(
                        f"{kind} 取消不占队列，超时后可重试，回放仅缓存完整结果",
                        first == second == 20 and arrivals == expected_calls and pool.active == 0,
                        str(arrivals),
                    )
                finally:
                    finish.set()
                    jobs = [job for job in (running, waiting, cancelled) if job is not None]
                    for task in jobs:
                        task.cancel()
                    await asyncio.gather(*jobs, return_exceptions=True)
        await service.close()


asyncio.run(_damage_queues_keep_fast_commands_responsive())


async def _test_managed_engine_recovery():
    from unittest.mock import AsyncMock, patch
    from core import damage_engine as de

    for portable in (False, True):
        with tempfile.TemporaryDirectory() as root:
            service = de.EngineService(Path(root))
            service.root.mkdir()
            service.installed = service.portable_installed = lambda: True
            name = "portable_child" if portable else "child"
            stalled, replacement = (
                SimpleNamespace(returncode=None),
                SimpleNamespace(returncode=None),
            )
            setattr(service, name, stalled)
            service.portable_child_port = 8754 if portable else 0
            service.token = ""
            ready = False

            async def probe(*args, **kwargs):
                if not ready:
                    raise de.EngineError("探活失败")
                return {"engine": de.NAME, "version": "1.2.3", "data_revision": "a" * 40}

            async def spawn(*args, **kwargs):
                nonlocal ready
                ready = True
                return replacement

            async def stop(proc):
                proc.returncode = -9

            service._stop = AsyncMock(side_effect=stop)
            run = (
                (lambda: service.ensure_portable(8754))
                if portable
                else (lambda: service.ensure_running({}))
            )
            with (
                patch.object(de, "_request", probe),
                patch.object(service, "_portable_health", probe),
                patch.object(asyncio, "create_subprocess_exec", side_effect=spawn) as create,
            ):
                await asyncio.gather(run(), run(), run())
                service._stop.assert_awaited_once_with(stalled)
                create.assert_awaited_once()
                assert getattr(service, name) is replacement
                assert service._managed_health[name].last_success > 0
                assert service._managed_health[name].failures == 0

                # 外部服务已经就绪且没有自有句柄，探活和关闭都不能终止它。
                setattr(service, name, None)
                await run()
                await service.close()
                service._stop.assert_awaited_once_with(stalled)
                create.assert_awaited_once()

        with tempfile.TemporaryDirectory() as root:
            service = de.EngineService(Path(root))
            service.root.mkdir()
            service.installed = service.portable_installed = lambda: True
            first = SimpleNamespace(returncode=None)
            service._stop = AsyncMock(side_effect=stop)
            ready = False
            with (
                patch.object(de, "_request", probe),
                patch.object(service, "_portable_health", probe),
                patch.object(
                    asyncio, "create_subprocess_exec", new=AsyncMock(return_value=first)
                ) as create,
                patch.object(asyncio, "sleep", new=AsyncMock()),
            ):
                for _ in range(2):
                    try:
                        await run()
                    except de.EngineError:
                        pass
                    else:
                        raise AssertionError("启动失败应限频并明确报错")
                assert getattr(service, name) is None
                service._stop.assert_awaited_once_with(first)
                create.assert_awaited_once()


async def _test_managed_port_switch_after_failure():
    from unittest.mock import AsyncMock, patch
    from core import damage_engine as de

    for reconfigure in (False, True):
        with tempfile.TemporaryDirectory() as root:
            service = de.EngineService(Path(root))
            service.root.mkdir()
            service.portable_installed = lambda: True
            child = SimpleNamespace(returncode=None)
            service._stop = AsyncMock()

            async def health(port, **kwargs):
                if port != 8766 or service.portable_child is not child:
                    raise de.EngineUnreachable("尚未启动")

            service._portable_health = health
            with patch.object(
                asyncio, "create_subprocess_exec", side_effect=[OSError(), child]
            ) as spawn:
                if reconfigure:
                    await service.reconfigure_portable(8765)
                for expected in ("无法启动", "冷却"):
                    try:
                        await service.ensure_portable(8765)
                    except de.EngineError as exc:
                        assert expected in str(exc)
                    else:
                        raise AssertionError("旧端口启动失败，应保留自己的冷却")
                assert service.portable_child is None and spawn.await_count == 1
                if reconfigure:
                    await service.reconfigure_portable(8766)
                await service.ensure_portable(8766)
                assert [call.args[-1] for call in spawn.await_args_list] == ["8765", "8766"]
                assert service.portable_child is child and service.portable_child_port == 8766
            await service.close()


asyncio.run(_test_managed_engine_recovery())
asyncio.run(_test_managed_port_switch_after_failure())

if FAILED:
    print(f"✗ {len(FAILED)} 项失败：" + "、".join(FAILED))
    sys.exit(1)
print("✓ 加载/刷新路径健壮性守卫全部通过")
