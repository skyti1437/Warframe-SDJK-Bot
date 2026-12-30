# -*- coding: utf-8 -*-
"""开源同步脚本的闸门守卫（python3 tests/test_sync_guard.py）

背景（两起真实事故）：
1. **2026-09-19**：`dist/package_release.py` 重建开源目录时是「先把目录清空（保留
   .git）再逐个复制」，清空到复制完成之间有十几秒窗口。有一次
   `dist/sync_opensource.py` 正好落在这个窗口里，于是「本地暂时缺了的文件」被当成
   用户意图 —— GitHub 上收到一份**删掉 8 个文件**的提交（含 `.gitignore`、CI
   workflow、`CHANGELOG.md`），16 秒后才被下一次同步补回。
2. **2026-09-25 18:23**：发版链**顺手**跑了一次同步（无说明、无授权），推上去的是
   **「v1.0.8 代码 + v1.0.7 标签」的半成品态** —— 与本地 stage 有 10 个文件不符
   （四个版本落点、CHANGELOG 缺条目、子集字体少 `≡ 犽` 两字、`.gitattributes`、
   `make_market_zip.py`）。当时四个版本落点**互相一致**（都还是 v1.0.7），所以
   「只比版本标签」的校验拦不住它；能拦住它的是「stage == HEAD 的开源投影」这条
   逐文件对拍。

这里钉住：
1. `guard_mass_delete()`：删除项可疑（命中关键文件 / 超过阈值）时拒绝提交；
2. 零变化不建提交（以前每次调用都会留一条历史，纯噪音）；
3. 防护必须发生在**任何写操作之前**；
4. **默认 dry-run**：不加 `--yes` 一个字节都不写远端；
5. **stage == HEAD 开源投影**（逐文件字节对拍）——半成品态必须被拒；
6. 版本落点一致 + stage 版本不得低于远端。

注：`dist/` 不进分发包，开源包里本测试自动跳过。
"""

from __future__ import annotations

import base64
import hashlib
import io
import re
import shlex
import sys
import tempfile
import time
from contextlib import redirect_stdout
from zipfile import ZipFile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
SYNC = ROOT / "dist" / "sync_opensource.py"
PKG = ROOT / "dist" / "package_release.py"

if not SYNC.is_file():
    # 开源包（分发包）里没有 dist/ —— 这些脚本本来就不对外发布
    print("[SKIP] dist/sync_opensource.py 不在当前副本内（开源包），跳过")
    sys.exit(0)

sys.path.insert(0, str(ROOT / "dist"))
import sync_opensource as S  # noqa: E402

FAILED: list[str] = []


def check(name: str, cond: bool, detail: str = ""):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  -> {detail}" if detail and not cond else ""))
    if not cond:
        FAILED.append(name)


# ---------------------------------------------------------------------------
# 1. 事故场景复现：删除 8 个文件里含关键文件 → 必须拒绝
# ---------------------------------------------------------------------------
ACCIDENT_GONE = [
    ".gitattributes",
    ".github/workflows/gitleaks.yml",
    ".gitignore",
    ".gitleaks.toml",
    "CHANGELOG.md",
    "build_damage_data.py",
    "build_de_data.py",
    "build_stances.py",
]
ok, why = S.guard_mass_delete(ACCIDENT_GONE, 155, allow=False)
check("★ 事故复现：8 个删除项（含关键文件）被拒绝", ok is False, why)
check("  拒绝原因指出关键文件", "关键文件" in why, why)

# 逐个关键文件都要拦得住（单删一个也不许）
for name in (
    ".gitignore",
    ".gitattributes",
    "README.md",
    "main.py",
    "metadata.yaml",
    "CHANGELOG.md",
    "LICENSE",
    "_conf_schema.json",
    ".github/workflows/gitleaks.yml",
    ".github/workflows/ci.yml",
):
    ok, why = S.guard_mass_delete([name], 155, allow=False)
    check(f"  单删关键文件也拒绝：{name}", ok is False, why)

# ---------------------------------------------------------------------------
# 2. 阈值：普通文件少量删除放行，成批删除拦住
# ---------------------------------------------------------------------------
ok, why = S.guard_mass_delete([], 155, allow=False)
check("无删除项 → 放行", ok is True, why)

ok, why = S.guard_mass_delete(["old_script.py"], 155, allow=False)
check("删 1 个普通文件 → 放行（阈值内重命名/清理是正常的）", ok is True, why)

ok, why = S.guard_mass_delete(["a.py", "b.py"], 155, allow=False)
check("删 2 个普通文件 → 放行（刚触绝对下限）", ok is True, why)

ok, why = S.guard_mass_delete(["a.py", "b.py", "c.py"], 155, allow=False)
check("删 3 个普通文件 → 拒绝（超绝对下限 2）", ok is False, why)

# 远端很大时按 1% 算：remote=1000 → limit = max(2, 10) = 10
ok, _ = S.guard_mass_delete([f"f{i}.py" for i in range(10)], 1000, allow=False)
check("远端 1000 个时删 10 个 → 放行（10 ≤ 1% 阈值）", ok is True)
ok, why = S.guard_mass_delete([f"f{i}.py" for i in range(11)], 1000, allow=False)
check("远端 1000 个时删 11 个 → 拒绝（超 1% 阈值）", ok is False, why)

# ---------------------------------------------------------------------------
# 3. 逃生门：--allow-mass-delete 才放行
# ---------------------------------------------------------------------------
ok, why = S.guard_mass_delete(ACCIDENT_GONE, 155, allow=True)
check("带 allow=True（--allow-mass-delete）→ 放行", ok is True, why)
check("  放行原因标注了显式确认", "显式确认" in why, why)
check(
    "阈值常量存在且合理",
    S.GUARD_ABS == 2 and 0 < S.GUARD_RATIO < 0.05,
    f"ABS={S.GUARD_ABS} RATIO={S.GUARD_RATIO}",
)
check(
    "命令行开关可被识别（不混进提交信息）",
    "--allow-mass-delete" not in S._resolve_msg(),
    S._resolve_msg(),
)

# ---------------------------------------------------------------------------
# 4. 源码级守卫：防护必须在写操作之前 + 零变化短路 + 默认 dry-run
# ---------------------------------------------------------------------------
src = SYNC.read_text(encoding="utf-8")
i_guard = src.index("guard_mass_delete(gone")
# ★ 锚点要用**写操作本身**：`/git/blobs` 也出现在只读的 read_remote_versions() 里
i_blob = src.index('api("POST", f"/repos/{OWNER}/{REPO}/git/blobs"')
i_tree = src.index('api("POST", f"/repos/{OWNER}/{REPO}/git/trees"')
i_nomsg = src.index("无需提交")
i_srcguard = src.index("本地开源目录不存在")
check("★ 删除闸门在创建任何 blob 之前执行", i_guard < i_blob, f"{i_guard} vs {i_blob}")
check("★ 零变化短路在建树之前执行", i_nomsg < i_tree, f"{i_nomsg} vs {i_tree}")
check("入口先校验本地目录存在", i_srcguard < i_blob, f"{i_srcguard} vs {i_blob}")
check(
    "零变化分支 return 0（不建提交）",
    bool(re.search(r"if not diff and not gone:\n(?:.*\n)*?\s+return 0", src)),
)
check(
    "import 本模块不再读凭据（离线可单测）",
    S._AUTH._cached is None and not re.search(r"^TOKEN = token\(\)", src, re.M),
)
check("模块级可见 --allow-mass-delete 开关", S.ALLOW_MASS_DELETE is False)

# ★ 2026-09-25 新增：默认 dry-run + 本地/远端闸门都在写操作之前
i_lgate = src.index("local_gates(files_blob")
i_rgate = src.index("remote_gate(stage_v")
i_dry = src.index("DRY-RUN")
check("★ 本地闸门在写操作之前执行", i_lgate < i_blob, f"{i_lgate} vs {i_blob}")
check("★ 远端版本闸门在写操作之前执行", i_rgate < i_blob, f"{i_rgate} vs {i_blob}")
check("★ dry-run 短路在写操作之前执行", i_dry < i_blob, f"{i_dry} vs {i_blob}")
check(
    "★ 默认 dry-run：只有显式 --yes 才推",
    re.search(r'^PUSH = "--yes" in FLAGS$', src, re.M) is not None,
)
check("本进程未带 --yes → PUSH 为 False（默认不推）", S.PUSH is False)

# ★★ 2026-09-26：零变化短路必须排在闸门**之后**（stage 过期时会静默空转）
#   实测事故：二次修复提交后跑同步，远端 push.py blob ≠ 本地，脚本却说「需更新 0」——
#   因为「零变化」是拿**磁盘 stage 目录**（构建产物，可能过期）跟远端比的。
# 锚点用**代码行**（注释里也出现了「无需提交」字样，别被注释骗到）
i_zero = src.index("if not diff and not gone:")
check(
    "★ 零变化短路在 local_gates 之后（stage 过期不得静默空转）",
    i_lgate < i_zero,
    f"local_gates@{i_lgate} vs 短路@{i_zero}",
)
check(
    "★ 零变化短路在闸门判定 `if not ok` 之后",
    src.index("if not ok:") < i_nomsg,
    f"{src.index('if not ok:')} vs {i_nomsg}",
)
check("★ 零变化文案点明「stage == HEAD 开源投影」前提", "stage == HEAD 开源投影 ⇒ 无需提交" in src)

# ---------------------------------------------------------------------------
# 5. 根因侧：构建脚本不得再「先清空再复制」+ .gitattributes 行尾要归一
# ---------------------------------------------------------------------------
if PKG.is_file():
    psrc = PKG.read_text(encoding="utf-8")
    i_cc = psrc.index("def copy_clean")
    i_next = psrc.index("\ndef ", i_cc + 10)
    body = psrc[i_cc:i_next]
    check(
        "★ copy_clean 先构建到 .new（不再先清空原目录）",
        ".new" in body and body.index("fresh.mkdir") < body.index("STAGE.iterdir()"),
    )
    check("★ copy_clean 仍保留 .git（开源目录是 git 仓库）", 'child.name == ".git"' in body)
    check("copy_clean 复制目标写成 fresh（不是 STAGE）", "dst = fresh / rel" in body)
    check("替换完成后清理 .new 残留", "shutil.rmtree(fresh" in body)
    # ★ 2026-09-25：与「只比版本标签拦不住半成品态」同源的坑——stage 的
    #   .gitattributes 曾是 CRLF（write_text 的 Windows 行为 + normalize_eol
    #   把它漏了），于是本地 git 看它是 LF、公开仓里是 CRLF，blob 永远对不上。
    i_ne = psrc.index("def normalize_eol")
    i_ne_end = psrc.index("\ndef ", i_ne + 10)
    ne_body = psrc[i_ne:i_ne_end]
    check(
        "★ normalize_eol 覆盖 dotfile（.gitattributes 不再漏）",
        'f.name.startswith(".")' in ne_body,
        ne_body[:120],
    )
    check(
        "★ normalize_eol 不碰 stage 自己的 .git/", '".git" in f.relative_to(STAGE).parts' in ne_body
    )
    with tempfile.TemporaryDirectory() as folder, patch.object(S.pr, "STAGE", Path(folder)):
        binary, ordinary = Path(folder) / "table.txt", Path(folder) / "note.txt"
        binary.write_bytes(b"a\r\n\0b")
        ordinary.write_bytes(b"a\r\nb")
        S.pr.normalize_eol()
        check(
            "normalize_eol 保留含 NUL 的二进制并归一一般文本",
            binary.read_bytes() == b"a\r\n\0b" and ordinary.read_bytes() == b"a\nb",
        )
else:
    print("[SKIP] dist/package_release.py 不在当前副本内")

# ---------------------------------------------------------------------------
# 6. 离线端到端：把网络换成记账本，验证 main() 的几条路径
# ---------------------------------------------------------------------------
FAKE_REF = {"object": {"sha": "a" * 40}}


class _FakeAPI:
    """把 S.api 换成记账本：读请求返回构造数据，写请求被记录。

    ★ 用 400（4xx）而不是 500 表示「不该被调到这里」—— api() 对 5xx 会自动
    退避重试（sleep 3+6 秒），会把测试拖慢。
    """

    def __init__(self, blobs: list[dict] | None = None):
        self.calls: list[tuple[str, str]] = []
        self.received = []
        self._blobs = blobs or []

    def __call__(self, method, path, payload=None, tries=3):
        self.calls.append((method, path))
        if method == "GET" and "/git/ref/heads/" in path:
            return 200, FAKE_REF
        # ★ 2026-09-26：闸门改为「先取 commit sha，再按 sha 取 tree」——
        #   桩要对上这个调用式（按分支名读 tree 已废弃，见 §12）
        if method == "GET" and "git/trees/" in path and "recursive=1" in path:
            return 200, {"tree": self._blobs}
        if method == "GET" and "/git/commits/" in path:
            return 200, {"tree": {"sha": "e" * 40}}
        if method == "POST" and path.endswith("/git/blobs"):
            data = base64.b64decode(payload["content"])
            self.received.append(data)
            return 201, {"sha": S.blob_sha(data)}
        if method == "POST" and path.endswith("/git/trees"):
            return 201, {"sha": "c" * 40}
        if method == "POST" and path.endswith("/git/commits"):
            return 201, {"sha": "d" * 40}
        if method == "PATCH" and "/git/refs/heads/" in path:
            return 200, {"object": {"sha": "d" * 40}}
        return 400, {"message": "不该被调用的接口"}

    @property
    def writes(self):
        return [c for c in self.calls if c[0] in ("POST", "PATCH", "PUT", "DELETE")]


def _run_main(fake, src: Path, *, push=True, gates=True, pypi_error=None) -> int:
    """用假 API + 临时 SRC 跑一次 main()（全程无网络、无真实仓库）。

    ★ 2026-09-25：main() 多了本地/远端闸门（仓库干净 / stage==HEAD 投影 /
    版本落点）。临时目录不是真仓库，必须**只打桩这两个缝**，否则测的就变成
    「桩目录不是真仓库」而不是被测行为。闸门本身在 §7~§9 单独测。
    """
    orig = (S.api, S.SRC, S.PUSH, S.local_gates, S.remote_gate)
    S.api, S.SRC, S.PUSH = fake, src, push
    if gates:
        S.local_gates = lambda *a, **k: (True, ["（测试打桩：本地闸门跳过）"])
        S.remote_gate = lambda *a, **k: (True, ["（测试打桩：远端闸门跳过）"])
    try:
        with patch.object(S, "verify_release_wheels", return_value=100, side_effect=pypi_error):
            return S.main()
    finally:
        (S.api, S.SRC, S.PUSH, S.local_gates, S.remote_gate) = orig


def _mk(d: Path, names, content: bytes = b"x"):
    for n in names:
        p = d / n
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content)


# 6a. 残缺目录（本地 2 个 / 远端 155 个）→ 拒绝，且**一个写请求都没有**
REMOTE_155 = sorted(set(ACCIDENT_GONE) | {f"core/f{i}.py" for i in range(147)})
with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    _mk(d, ["core/f1.py", "core/f2.py"])
    fake = _FakeAPI([{"path": p, "type": "blob", "sha": "deadbeef"} for p in REMOTE_155])
    rc = _run_main(fake, d)
    check("★ 端到端：残缺目录 → main() 返回 1（拒绝同步）", rc == 1, f"rc={rc}")
    check("★ 端到端：拒绝时没有任何写请求（远端毫发无损）", not fake.writes, str(fake.writes))
    check(
        "  但仍读了远端 ref/tree（先比较再决定）", any("git/ref/heads" in p for _, p in fake.calls)
    )

# 6b. 零变化 → 返回 0 且不建提交
with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    names = ["core/f1.py", "core/f2.py"]
    _mk(d, names)
    fake = _FakeAPI([{"path": n, "type": "blob", "sha": S.blob_sha(b"x")} for n in names])
    rc = _run_main(fake, d)
    check("★ 端到端：内容一致 → main() 返回 0", rc == 0, f"rc={rc}")
    check("★ 端到端：零变化不产生任何写请求（不再留空提交）", not fake.writes, str(fake.writes))

# 6c. 正常更新（1 个新文件、0 删除）+ 显式 --yes → 放行并真的推送
with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    _mk(d, ["core/f1.py", "core/f2.py", "core/new.py"])
    fake = _FakeAPI(
        [{"path": n, "type": "blob", "sha": S.blob_sha(b"x")} for n in ("core/f1.py", "core/f2.py")]
    )
    rc = _run_main(fake, d, push=True)
    check("★ 端到端：正常新增文件 + --yes → 放行（闸门不误伤正常同步）", rc == 0, f"rc={rc}")
    check(
        "  确实发起了写请求（上传 blob + 更新 ref）",
        any(p.endswith("/git/blobs") for _, p in fake.writes)
        and any("/git/refs/heads/" in p for _, p in fake.writes),
        str(fake.writes),
    )

# 本地闸门实际对拍这份快照。随后在远端版本检查阶段改写同路径同长度文件。
with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    projection = {
        "README.md": b"# v1.0.8",
        "CHANGELOG.md": b"## v1.0.8",
        "CHANGELOG.en.md": b"## v1.0.8",
        "metadata.yaml": b"version: v1.0.8",
        "core/__init__.py": b'__version__ = "1.0.8"',
        "main.py": b'@register("p","a","d","1.0.8")',
        "core/example.py": b"approved",
    }
    for rel, content in projection.items():
        _mk(d, [rel], content)
    fake = _FakeAPI(
        [
            {"path": k, "sha": S.blob_sha(v), "type": "blob"}
            for k, v in projection.items()
            if k != "core/example.py"
        ]
    )

    def after_projection(version, remote):
        (d / "core/example.py").write_bytes(b"tampered")
        return True, []

    with (
        patch.object(S, "stage_files", wraps=S.stage_files) as read_stage,
        patch.object(S, "repo_dirty_lines", return_value=[]),
        patch.object(S, "expected_stage", return_value=projection) as project,
        patch.object(S, "remote_gate", side_effect=after_projection),
    ):
        rc = _run_main(fake, d, gates=False)
    check(
        "通过闸门后等长改写磁盘，模拟接收端只收到获准字节",
        rc == 0
        and fake.received == [b"approved"]
        and (d / "core/example.py").read_bytes() == b"tampered",
    )
    check(
        "一次读取 stage，投影按固定候选 SHA 重算",
        read_stage.call_count == 1 and project.call_args.args == (ROOT, S.candidate_sha(ROOT)),
    )
    tainted = {**projection, "core/example.py": b"# invalid utf8 \xff"}
    with (
        patch.object(S, "repo_dirty_lines", return_value=[]),
        patch.object(S, "expected_stage", return_value=tainted),
    ):
        allowed, reasons = S.local_gates(tainted, d, "abc")
        check(
            "逐字节一致的投影仍需通过文本门禁",
            not allowed and any("UTF-8" in line for line in reasons),
        )
    fake = _FakeAPI()
    with patch.object(
        S, "_resolve_msg", return_value="更新资料\n\n" + "Reviewed-by: " + "Co" + "dex"
    ):
        check("提交尾注命中清理门禁时没有写请求", _run_main(fake, d) != 0 and not fake.writes)
    with patch.object(
        S,
        "_resolve_msg",
        return_value="更新说明\n\n目录 " + "/".join(("", "Users", "sample", "src")),
    ):
        fake = _FakeAPI()
        check("提交正文的本机路径在首次写入前拦截", _run_main(fake, d) != 0 and not fake.writes)
    with patch("scripts.check_public_material.scan_attachments", side_effect=OSError):
        fake = _FakeAPI()
        check("提交说明扫描不可用时拒绝写入", _run_main(fake, d) != 0 and not fake.writes)

# 6d. 同样的更新，但**不带 --yes**（默认 dry-run）→ 0 写请求
with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    _mk(d, ["core/f1.py", "core/f2.py", "core/new.py"])
    fake = _FakeAPI(
        [{"path": n, "type": "blob", "sha": S.blob_sha(b"x")} for n in ("core/f1.py", "core/f2.py")]
    )
    rc = _run_main(fake, d, push=False)
    check("★ 端到端：默认 dry-run → 返回 0 且零写请求", rc == 0, f"rc={rc}")
    check(
        "★ 端到端：dry-run 不发任何 POST/PATCH（远端毫发无损）", not fake.writes, str(fake.writes)
    )

with tempfile.TemporaryDirectory() as tmp:
    directory = Path(tmp)
    _mk(directory, [S.MANIFEST_PATH], b"approved-manifest")
    fake = _FakeAPI([])
    error = ValueError("Windows wheel 的 bytes 不符")
    check(
        "PyPI 对拍失败在任何公开写入之前拦截",
        _run_main(fake, directory, pypi_error=error) == 1 and not fake.writes,
    )


# 6e. 本地目录不存在 → 立即拒绝，连读请求都不发
fake = _FakeAPI([])
rc = _run_main(fake, Path(tempfile.gettempdir()) / "definitely_not_here_9527")
check(
    "★ 端到端：目录不存在 → 返回 1 且不发任何请求",
    rc == 1 and not fake.calls,
    f"rc={rc} calls={fake.calls}",
)

# ---------------------------------------------------------------------------
# 7. 版本落点：按落点语义解析（不是无脑取第一个数字）
# ---------------------------------------------------------------------------
check(
    "README 首行取版本",
    S.version_of_file("README.md", "# AstrBot 插件 · Warframe SDJKBOT v1.0.8（`x`）\n")
    == (1, 0, 8),
)
check(
    "metadata.yaml 取 version 行",
    S.version_of_file("metadata.yaml", "name: x\nversion: v1.0.8\nauthor: y\n") == (1, 0, 8),
)
check(
    "core/__init__.py 取 __version__",
    S.version_of_file("core/__init__.py", '__version__ = "1.0.8"\n') == (1, 0, 8),
)
MAIN_TXT = (
    '@register("astrbot_plugin_warframe_sdjkbot", "skyti1437",\n'
    '          f"{BRAND}：世界状态 / 市场查价 / 蹲点推送",\n'
    '          "1.0.8")\n'
)
check(
    "main.py @register 第 4 参（跨行）取版本", S.version_of_file("main.py", MAIN_TXT) == (1, 0, 8)
)
check(
    "注册描述中的数字不替代第四个版本参数",
    S.version_of_file("main.py", MAIN_TXT.replace("世界状态", "兼容 2.3.4 " + "说明" * 260))
    == (1, 0, 8),
)
damaged_version = b"version: v1.0.8\n# \xff"
check(
    "本地版本文件编码损坏时报告读不出",
    S.read_versions({"metadata.yaml": damaged_version})["metadata.yaml"] is None,
)
with patch.object(
    S, "api", return_value=(200, {"content": base64.b64encode(damaged_version).decode()})
):
    check(
        "远端版本文件使用相同的严格解码",
        not S.read_remote_versions({"metadata.yaml": "metadata"})[0],
    )
with patch.object(
    S, "api", return_value=(200, {"content": base64.b64encode(b"name: example").decode()})
):
    check(
        "已有版本文件但内容缺失时不能按首次同步放行",
        not S.remote_gate((1, 0, 8), {"metadata.yaml": "metadata"})[0],
    )
check(
    "CHANGELOG 首条小节取版本",
    S.version_of_file("CHANGELOG.md", "# 更新日志\n\n说明…\n\n## v1.0.8\n- x\n\n## v1.0.7\n- y\n")
    == (1, 0, 8),
)
check("解析不到时返回 None", S.version_of_file("metadata.yaml", "name: x\n") is None)

V_OK = {k: (1, 0, 8) for k in S.VERSION_SOURCES}
ok, why = S.versions_agree(V_OK)
check("四个落点同号 → 通过", ok is True, why)
ok, why = S.versions_agree({**V_OK, "metadata.yaml": (1, 0, 7)})
check("★ 落点不一致 → 拒绝", ok is False and "不一致" in why, why)
ok, why = S.versions_agree({**V_OK, "README.md": None})
check("★ 落点缺失/读不出 → 拒绝", ok is False and "缺失" in why, why)

# ---------------------------------------------------------------------------
# 8. ★ 半成品态必须被拒：stage ≠ HEAD 的开源投影
# ---------------------------------------------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    _mk(d, ["main.py"], b"V1.0.8\n")
    check(
        "投影一致 → 无问题",
        S.stage_projection_diff(S.stage_files(d), {"main.py": b"V1.0.8\n"}) == [],
    )

    probs = S.stage_projection_diff(
        S.stage_files(d), {"main.py": b"V1.0.8\n", "core/new_feature.py": b"new\n"}
    )
    check(
        "★ 半成品态①：HEAD 有而 stage 没有（没重跑构建）→ 报缺失",
        any("缺少应有文件" in p for p in probs),
        str(probs),
    )

    probs = S.stage_projection_diff(S.stage_files(d), {"main.py": b"V1.0.7\n"})
    check(
        "★ 半成品态②：stage 里是 HEAD 没有的内容（含未提交改动）→ 报不符",
        any("与 HEAD 不符" in p for p in probs),
        str(probs),
    )

    _mk(d, ["core/uncommitted.py"], b"half\n")
    probs = S.stage_projection_diff(S.stage_files(d), {"main.py": b"V1.0.8\n"})
    check("★ 半成品态③：stage 多出未提交文件 → 报多余", any("多出" in p for p in probs), str(probs))

# 真实的 09-25 事故形态：stage 的版本落点落后于 HEAD 的投影
with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    _mk(d, ["main.py", "metadata.yaml"], b'@register("x", "y", "1.0.7")\n')
    expected = {"main.py": b'@register("x", "y", "1.0.8")\n', "metadata.yaml": b"version: v1.0.7\n"}
    probs = S.stage_projection_diff(S.stage_files(d), expected)
    check(
        "★ 事故形态复现：stage 落后于 HEAD 投影 → 报不符",
        any("main.py" in p and "不符" in p for p in probs),
        str(probs),
    )
    ok, why = S.versions_agree(
        S.read_versions(
            {
                "README.md": b"v1.0.7\n",
                "metadata.yaml": b"version: v1.0.7\n",
                "core/__init__.py": b'__version__ = "1.0.7"\n',
                "CHANGELOG.md": b"## v1.0.7\n",
                "CHANGELOG.en.md": b"## v1.0.7\n",
                "main.py": MAIN_TXT.replace('"1.0.8"', '"1.0.7"').encode(),
            }
        )
    )
    check(
        "（注：事故当时四个落点**互相一致**（都 v1.0.7），所以只比版本标签"
        "拦不住 → 必须靠投影对拍）",
        ok is True,
        why,
    )

# ---------------------------------------------------------------------------
# 9. 远端版本闸门：不得往回推
# ---------------------------------------------------------------------------
R_OLD = {k: (1, 0, 7) for k in S.VERSION_SOURCES}
R_NEW = {k: (1, 0, 8) for k in S.VERSION_SOURCES}
ok, lines = S.remote_version_gate((1, 0, 8), R_OLD)
check("stage 版本高于远端 → 放行", ok is True, str(lines))
ok, lines = S.remote_version_gate((1, 0, 7), R_OLD)
check("同版本重推（标签/内容对齐修复）→ 放行", ok is True, str(lines))
ok, lines = S.remote_version_gate((1, 0, 7), R_NEW)
check("★ stage 版本低于远端 → 拒绝", ok is False and "低于远端" in lines[0], str(lines))
ok, lines = S.remote_version_gate(None, R_NEW)
check("★ 读不出 stage 版本 → 拒绝", ok is False, str(lines))
ok, lines = S.remote_version_gate((1, 0, 8), {k: None for k in S.VERSION_SOURCES})
check("远端没有版本落点（首次同步）→ 放行且注明跳过", ok is True and "跳过" in lines[0], str(lines))

# ---------------------------------------------------------------------------
# 10. 真实仓库侧写：HEAD 的开源投影必须还原出基线文件数
# ---------------------------------------------------------------------------
if PKG.is_file() and (ROOT / ".git").exists():
    import package_release as P  # noqa: E402

    with tempfile.TemporaryDirectory() as folder:
        import subprocess

        repo = Path(folder)

        def git_output(*args, data=b""):
            return subprocess.check_output(["git", "-C", str(repo), *args], input=data).strip()

        git_output("init", "-q", "--template=")
        digest = git_output("hash-object", "-w", "--stdin", data=b"content")
        odd = "资料\tA\nB.txt"
        entry = b" blob " + digest + b"\t" + odd.encode() + b"\0"
        tree = git_output("mktree", "-z", data=b"100644" + entry).decode()
        check("Git 树保留制表符与换行文件名", S.head_tree(repo, tree) == {odd: digest.decode()})
        tree = git_output("mktree", "-z", data=b"120000" + entry).decode()
        try:
            S.head_tree(repo, tree)
        except RuntimeError:
            refused = True
        else:
            refused = False
        check("候选 Git 树的链接无法充当普通文件", refused)

    records = {
        "main.py": b"pass\n",
        "_conf_schema.json": b"{}",
        "dist/OPENSOURCE_README.md": b"README\n",
        "core/__init__.py": b'__version__ = "1.2.3"\n',
        "core/parser.py": b"COMMAND_ALIASES: dict = {'help': ['wfhelp']}\n",
        "core/table.md": b"one\r\ntwo\r\n",
        "profile.json": (ROOT / "profile.json").read_bytes(),
        "logo.png": b"x\x00\r\ny",
    }
    records.update({path: (ROOT / path).read_bytes() for path in P.SKIN_TEMPLATE})
    for path in ("views/00-sdjk/index.html", "pages/sdjk/index.html"):
        records[path] = (ROOT / path).read_bytes()
    tree = {name: S.blob_sha(data) for name, data in records.items()}
    with (
        patch.object(S, "head_tree", return_value=tree),
        patch.object(
            S, "_head_blobs", return_value={tree[name]: data for name, data in records.items()}
        ),
    ):
        projected = S.expected_stage(ROOT, "candidate")
        check(
            "投影从候选解析器中读取主指令数量，不借用工作树的数量",
            "**1 个主指令**" in projected["metadata.yaml"].decode("utf-8"),
        )
        check(
            "候选投影和打包共享换行规则并保留二进制",
            projected["core/table.md"] == b"one\ntwo\n"
            and projected["logo.png"] == records["logo.png"],
        )

    try:
        commit = S.candidate_sha(ROOT)
        private_mode = P._OSS_MODE
        exp = S.expected_stage(ROOT, commit)
        check("重算公开投影保留原打包模式", P._OSS_MODE == private_mode)
        import ast

        registration = next(
            node
            for node in ast.walk(ast.parse(exp["main.py"]))
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "register"
        )
        check("候选提交的多行注册声明使用公开作者", registration.args[1].value == P.OSS_AUTHOR)
        package_sha = S.head_tree(ROOT, commit)["dist/package_release.py"]
        package_source = S._head_blobs(ROOT, [package_sha])[package_sha].decode("utf-8")
        baseline = re.search(r"^EXPECTED_OSS_STAGE_FILES = (\d+)$", package_source, re.M)
        assert baseline, f"{commit} 缺少开源 stage 文件数基线"
        head_count = int(baseline[1])
        check(
            f"★ 真实仓库：HEAD 的开源投影 == 同一提交的基线 {head_count} 个文件",
            len(exp) == head_count,
            f"投影 {len(exp)} vs 基线 {head_count}",
        )
        check(
            "投影里含 6 个变换产出（main.py/_conf_schema.json/README/metadata/"
            ".gitignore/.gitattributes）",
            S.TRANSFORM_FILES <= set(exp),
            str(sorted(S.TRANSFORM_FILES - set(exp))),
        )
        stage = S.SRC
        if stage.is_dir():
            probs = S.stage_projection_diff(S.stage_files(stage), exp)
            extra = [p for p in probs if "多出" in p]
            check(
                "★ 真实仓库：stage 里没有未提交/未预期文件（危险方向）", not extra, str(extra[:3])
            )
            if probs:
                print(
                    f"[INFO] 当前 stage 相对 HEAD 有 {len(probs)} 处差异"
                    "（多为「提交后没重跑构建」的正常落后；"
                    "推送前 sync 闸门会强制要求一致）"
                )
    except RuntimeError as e:
        print(f"[SKIP] 无法重算投影：{e}")
else:
    print("[SKIP] 不是私有仓库副本（缺 dist/ 或 .git）")

# ---------------------------------------------------------------------------
# 11. 市场打包可复现（2026-09-26）：zip 条目时间戳固定 → 同内容 ⇒ 同 sha
#     （此前取文件 mtime，内容没变、重建却换 sha，上传期两次被迫冻结重建）
# ---------------------------------------------------------------------------
MK = ROOT / "scripts" / "make_market_zip.py"
if MK.is_file():
    import os  # noqa: E402

    sys.path.insert(0, str(ROOT / "scripts"))
    import make_market_zip as M  # noqa: E402

    base = M._zip_datetime()
    check(
        "★ 市场打包：条目时间戳固定且合法（≥1980）",
        base == M._zip_datetime() and base[0] >= 1980,
        str(base),
    )
    check(
        "  固定值 = 常量默认（不是当前时间）",
        base == time.gmtime(M.ZIP_EPOCH_DEFAULT)[:6],
        f"{base} vs {time.gmtime(M.ZIP_EPOCH_DEFAULT)[:6]}",
    )
    os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
    check(
        "  SOURCE_DATE_EPOCH 可覆盖（reproducible-builds 惯例）",
        M._zip_datetime()[0] == 2023,
        str(M._zip_datetime()),
    )
    os.environ["SOURCE_DATE_EPOCH"] = "100"
    check(
        "  早于 zip 下限的值抬到 1980（避免打包报错）",
        M._zip_datetime()[0] == 1980,
        str(M._zip_datetime()),
    )
    os.environ["SOURCE_DATE_EPOCH"] = "not-a-number"
    check("  非法值回落默认（不抛异常）", M._zip_datetime() == base, str(M._zip_datetime()))
    os.environ["SOURCE_DATE_EPOCH"] = str(10**90)
    check(
        "超过 ZIP 上限的时间取最后一个可表示时刻", M._zip_datetime() == (2107, 12, 31, 23, 59, 58)
    )
    del os.environ["SOURCE_DATE_EPOCH"]
    msrc = MK.read_text(encoding="utf-8")
    check(
        "★ 写 zip 走 ZipInfo + date_time（不再 z.write 取 mtime）",
        "zipfile.ZipInfo(" in msrc and "date_time=dt" in msrc and "z.write(f" not in msrc,
    )
    check("  权限位固定（不受 umask 影响）", "external_attr" in msrc)

    import package_release as P  # noqa: E402

    view_entries = {
        "pages/sdjk/index.html",
        "views/00-sdjk/index.html",
        "views/fissure-watch/index.html",
        "views/loadout-compare/index.html",
    }
    retired = {
        f"core/data/{base}{suffix}.json"
        for base in ("portable_reference_builds", "portable_trait_matrix")
        for suffix in ("", "_overguard", "_shield")
    } | {"core/data/riven_reroll_comparisons.json"}
    retained = {
        f"core/data/{name}.json"
        for name in (
            "portable_display_names",
            "riven_weapon_index",
            "weapons_stats",
            "mods_stats",
            "arcanes_stats",
            "enemies",
            "evolutions",
            "incarnon_forms",
            "weapon_attacks",
            "weapon_deployments",
            "stances_stats",
            "de/loadout_tc_names",
        )
    }
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        stage = root / "stage"
        with (
            patch.object(P, "STAGE", stage),
            patch.object(P, "_OSS_MODE", True),
            redirect_stdout(io.StringIO()),
        ):
            P.copy_clean()
            P.strip_private_integrations()
            P.apply_opensource_facade()
            P.normalize_eol()
        projection = S.stage_files(stage)
        market = M.market_files(projection)
        check(
            "开源投影已移除七张离线表并保留显示、武器和配装基础数据",
            not retired & projection.keys() and retained <= projection.keys(),
            str(sorted((retired & projection.keys()) | (retained - projection.keys()))),
        )
        check(
            "当前工作树的 stage、市场实数均等于各自的发布基线",
            len(projection) == P.EXPECTED_OSS_STAGE_FILES == M.EXPECTED_STAGE_FILES
            and len(market) == M.EXPECTED_MARKET_ENTRIES,
            f"stage {len(projection)} / 市场 {len(market)}",
        )
        expected_pages = {key: (ROOT / key).read_bytes() for key in view_entries}
        for key in ("pages/sdjk/index.html", "views/00-sdjk/index.html"):
            expected_pages[key] = P.include_skin_center(
                expected_pages[key].decode(), lambda p: (ROOT / p).read_text(encoding="utf-8")
            ).encode()
        controls = {"views/fissure-watch/index.html", "views/loadout-compare/index.html"}
        for key in controls:
            expected_pages[key] = P.include_interface_view(
                key, expected_pages[key].decode(), lambda p: (ROOT / p).read_text(encoding="utf-8")
            ).encode()
        check(
            "交互页只装配一次受控布局，去除装配内容后与原页面逐字节相同",
            controls == set(P.INTERACTIVE_VIEWS)
            and all(
                projection[name].count(b"globalThis.sdjkInterface=(()") == 1
                and projection[name]
                .replace(b"\n" + (ROOT / "dist/interface_view.js").read_bytes() + b"\n", b"")
                .replace((ROOT / "dist/interface_view.css").read_bytes() + b"\n", b"")
                == (ROOT / name).read_bytes()
                for name in controls
            ),
        )
        check(
            "四个页面与装配结果逐字节一致，运维入口各装配一次皮肤管理和界面工坊",
            all(projection[name] == expected_pages[name] for name in view_entries)
            and projection["pages/sdjk/index.html"].count(b'id="skinCenter"') == 1
            and projection["pages/sdjk/index.html"].count(b'id="interfaceHub"') == 1
            and projection["pages/sdjk/index.html"].count(b"const interfaceDashboard =") == 1
            and "views/sdjk/index.html" not in projection
            and projection["pages/sdjk/index.html"] == projection["views/00-sdjk/index.html"],
        )
        archive_path = root / "market.zip"
        with redirect_stdout(io.StringIO()):
            M.make_github_archive(projection, archive_path)
        with ZipFile(archive_path) as archive:
            entries = {
                item.filename.split("/", 1)[1]: item
                for item in archive.infolist()
                if not item.is_dir()
            }
            check(
                "市场 ZIP 有四个完整页面入口且排除维护工具、测试及 OCR 下载件",
                all(archive.read(entries[name]) == projection[name] for name in view_entries)
                and not any(
                    name.startswith(("scripts/", "tests/")) or name.endswith((".whl", ".onnx"))
                    for name in entries
                ),
            )
            check(
                "市场 ZIP 不含七张离线表，显示和配装基础数据与工作树逐字节一致",
                not retired & entries.keys()
                and retained <= entries.keys()
                and all(
                    archive.read(entries[name]) == (ROOT / name).read_bytes() for name in retained
                ),
                str(sorted((retired & entries.keys()) | (retained - entries.keys()))),
            )

    archive_keep = {
        "main.py": b"print(1)\n",
        "metadata.yaml": b"version: v1.2.9\n",
        "_conf_schema.json": b"{}",
        "requirements.txt": b"pillow\n",
        "README.md": b"# Warframe\n",
        "CHANGELOG.md": b"# v1.2.9\n",
        "LICENSE": b"GPL-3.0\n",
        "logo.png": b"\x00\xff",
        "core/__init__.py": b"__version__ = '1.2.9'\n",
        "core/data/tables.json": b'{"test":true}',
        "core/data/fonts/NotoSansCJKsc-Subset-Regular.otf": b"\x00\xff",
        "core/data/fonts/OFL.txt": b"OFL-1.1\n",
        **{name: b"<p>Warframe</p>\n" for name in view_entries},
        ".astrbot-plugin/i18n/zh-CN.json": b"{}",
    }
    archive_drop = {
        ".gitattributes": P.OSS_GITATTRIBUTES.encode(),
        ".gitignore": b"__pycache__/\n",
        ".gitleaks.toml": b"",
        ".github/workflows/ci.yml": b"",
        "tests/test_dummy.py": b"",
        "scripts/nested/dev.py": b"",
        "assets/readme/help.png": b"\x00",
        "README.en.md": b"# English documentation\n",
        "CHANGELOG.en.md": b"# Changelog\n\n## v1.2.9\n",
        "pyproject.toml": b"",
        "build_damage_data.py": b"",
        "build_de_data.py": b"",
        "build_stances.py": b"",
    }
    archive_keep["metadata.yaml"] += b"views:\n  - name: 00-sdjk\n    target: plugin_page\n"
    archive_keep[M.MANIFEST_PATH] = (ROOT / M.MANIFEST_PATH).read_bytes()
    archive_input = {**archive_keep, **archive_drop}
    for name in view_entries:
        try:
            M.market_files({k: v for k, v in archive_input.items() if k != name})
        except ValueError as exc:
            check(f"市场归档拒绝缺少 {name}", name in str(exc))
        else:
            check(f"市场归档拒绝缺少 {name}", False)
    for name in ("core/ocr/runtime.whl", "core/ocr/model.onnx"):
        try:
            M.market_files({**archive_input, name: b"fixture"})
        except ValueError as exc:
            check(f"市场包拒绝本地 OCR 安装产物 {name}", name in str(exc))
        else:
            check(f"市场包拒绝本地 OCR 安装产物 {name}", False)
    for name in (
        "core/._names.json",
        "core/._cache/table.json",
        "core/./table.json",
        "core//table.json",
        "D:/table.json",
    ):
        try:
            M.market_files({**archive_input, name: b"{}"})
        except ValueError:
            blocked = True
        else:
            blocked = False
        check(f"市场投影拒绝不应发布的成员 {name}", blocked)
    check(
        "含空格的合法目录保留",
        M.market_files({**archive_input, "core/资料 A/test.json": b"{}"})["core/资料 A/test.json"]
        == b"{}",
    )
    with tempfile.TemporaryDirectory() as temp:
        archive_path = Path(temp) / "first.zip"
        M.make_github_archive(archive_input, archive_path)
        with ZipFile(archive_path) as archive:
            file_entries = [entry for entry in archive.infolist() if not entry.is_dir()]
            roots = {entry.filename.split("/", 1)[0] for entry in file_entries}
            archive_payload = {
                entry.filename.partition("/")[2]: archive.read(entry) for entry in file_entries
            }
        check(
            "★ GitHub 归档：开发文件全部排除，运行文件逐字节保留",
            archive_payload == archive_keep
            and len(file_entries) == len(archive_keep)
            and len(roots) == 1,
            str(sorted(archive_payload.keys() ^ archive_keep.keys())),
        )
        check(
            "  GitHub 归档过滤不修改完整开源投影",
            archive_input == {**archive_keep, **archive_drop},
        )
        another_dir = Path(temp) / "another"
        another_dir.mkdir()
        os.utime(another_dir, (1_700_000_000, 1_700_000_000))
        another_zip = another_dir / "second.zip"
        M.make_github_archive(dict(reversed(list(archive_input.items()))), another_zip)
        check(
            "  GitHub 归档字节不随输入顺序和输出目录变化",
            archive_path.read_bytes() == another_zip.read_bytes(),
        )

        # Git 将提交时刻转成系统本地的 ZIP 成员时间。两个相反时区应得到同一文件。
        for tz in ("UTC-8", "UTC+8"):
            with patch.dict(os.environ, {"TZ": tz}):
                target = another_dir / f"{tz}.zip"
                M.make_github_archive(archive_input, target, top=1)
                with ZipFile(target) as built:
                    dates = {entry.date_time for entry in built.infolist()}
                check(
                    f"  Git 归档不受主机时区 {tz} 影响，进程环境保持原样",
                    dates == {(2026, 1, 1, 0, 0, 0)}
                    and target.read_bytes() == archive_path.read_bytes()
                    and os.environ["TZ"] == tz,
                )

        attrs = P.OSS_GITATTRIBUTES.splitlines(keepends=True)
        without_test_rule = "".join(
            line
            for line in attrs
            if not (
                line.split()
                and line.split()[0].lstrip("/").split("/", 1)[0] == "tests"
                and "export-ignore" in line.split()[1:]
            )
        )
        check("  缺失排除规则的探针实际删除了 tests 规则", without_test_rule != P.OSS_GITATTRIBUTES)
        existing_zip = Path(temp) / "existing.zip"
        sentinel = b"existing output"
        existing_zip.write_bytes(sentinel)
        for label, broken_attrs in (
            ("缺失 tests 排除规则", without_test_rule),
            ("错误排除 core 目录", P.OSS_GITATTRIBUTES + "\n/core export-ignore\n"),
        ):
            broken = {**archive_input, ".gitattributes": broken_attrs.encode()}
            try:
                M.make_github_archive(broken, existing_zip)
            except (ValueError, RuntimeError):
                check("  拒绝" + label + "且保留已有输出", existing_zip.read_bytes() == sentinel)
            else:
                check("  拒绝" + label, False)

        with patch.object(M, "MAX_MARKET_BYTES", 1):
            try:
                M.make_github_archive(archive_input, existing_zip)
            except ValueError as exc:
                check(
                    "  拒绝超过体积上限的归档且保留已有输出",
                    "超过 1 字节上限" in str(exc) and existing_zip.read_bytes() == sentinel,
                    str(exc),
                )
            else:
                check("  拒绝超过体积上限的归档且保留已有输出", False)

        archive_size = archive_path.stat().st_size
        for budget, enforce, hard, code, warning in (
            (archive_size, True, archive_size, True, False),
            (archive_size - 1, False, archive_size, True, True),
            (archive_size - 1, True, archive_size, False, True),
            (archive_size, False, archive_size - 1, False, False),
        ):
            ledger = io.StringIO()
            existing_zip.write_bytes(sentinel)
            try:
                with redirect_stdout(ledger), patch.object(M, "MAX_MARKET_BYTES", hard):
                    M.make_github_archive(
                        archive_input, existing_zip, budget=budget, enforce=enforce, top=0
                    )
            except ValueError:
                result = False
            else:
                result = True
            output = ledger.getvalue()
            matches = [
                (name, int(raw), int(compressed))
                for name, raw, compressed in (
                    line.split("\t") for line in output.splitlines()[2:] if "\t" in line
                )
            ]
            actual_ledger = sorted(
                (
                    (entry.filename.partition("/")[2], entry.file_size, entry.compress_size)
                    for entry in file_entries
                ),
                key=lambda item: (-item[2], item[0]),
            )
            check(
                f"工程预算 {budget} / 严格 {enforce} / 硬限 {hard} 边界、ZipInfo 全账本和原子输出",
                result is code
                and ("工程预算超出 1 B" in output) is warning
                and matches == actual_ledger
                and f"ZIP {archive_size} B" in output
                and existing_zip.read_bytes() == (archive_path.read_bytes() if code else sentinel),
                output,
            )

        public_repo = Path(temp) / "public"
        public_repo.mkdir()
        required_runtime = {
            "core/loadout_names.py",
            "core/data/de/loadout_tc_names.json",
            "core/data/fonts/NotoSansCJKsc-Subset-Regular.otf",
            "core/data/fonts/OFL.txt",
            "core/data/wiki_effect_zh.json",
            "core/data/asset_packs.json",
            "core/asset_packs.py",
            "core/game_terms.py",
            "core/ui_messages.py",
            "core/data/legacy_term_ids.json",
            "core/data/rotations.json",
            "core/data/de/acrichis_week.json",
            "core/data/de/natahgasa_week.json",
        }
        public_files = {
            **archive_input,
            **{name: (ROOT / name).read_bytes() for name in required_runtime},
        }
        public_files["tests/test_asset_packs.py"] = (
            ROOT / "tests/test_asset_packs.py"
        ).read_bytes()
        public_files["tests/test_multilang_core.py"] = (
            ROOT / "tests/test_multilang_core.py"
        ).read_bytes()
        for n in range(M.EXPECTED_MARKET_ENTRIES - len(M.market_files(public_files))):
            public_files[f"core/data/example-{n:03}.txt"] = b"zip ledger entry"
        for n in range(M.EXPECTED_STAGE_FILES - len(public_files)):
            public_files[f"tests/example-{n:03}.txt"] = b"export-ignore"
        for name, data in public_files.items():
            path = public_repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        M._git(public_repo, "init", "-q", "--template=")
        M._git(public_repo, "add", "-f", "--all")
        M._git(
            public_repo,
            "-c",
            "user.name=Archive Test",
            "-c",
            "user.email=test@example.invalid",
            "-c",
            "commit.gpgSign=false",
            "commit",
            "-qm",
            "归档测试",
        )
        check("公开归档夹具的静态种子合规", not M._seed_problems(public_files))
        public_sha = M._git(public_repo, "rev-parse", "HEAD").decode().strip()
        # 刻意让工作树内容异于提交，公开入口只使用同一固定提交。
        (public_repo / ".gitattributes").write_text("/core export-ignore\n", encoding="utf-8")
        (public_repo / "main.py").write_bytes(b"uncommitted")
        stdout = io.StringIO()
        public_zip = Path(temp) / "public.zip"
        with (
            patch.object(M, "ROOT", public_repo),
            patch.object(M, "verify_release_wheels", return_value=100),
            patch.object(
                sys,
                "argv",
                [
                    str(MK),
                    "--github-archive",
                    "--public-checkout",
                    "--budget-bytes",
                    "9500000",
                    str(public_zip),
                ],
            ),
            redirect_stdout(stdout),
        ):
            result = M.main()
        output = stdout.getvalue()
        check("公开 checkout 由真实临时 Git 提交打包", result == 0 and public_zip.is_file(), output)
        if result == 0:
            with ZipFile(public_zip) as z:
                prefix = f"Warframe-SDJK-Bot-{public_sha}/"
                entries = [i for i in z.infolist() if not i.is_dir()]
                runtime = {i.filename.removeprefix(prefix): z.read(i) for i in entries}
            ranking = sorted(
                ((i.filename.removeprefix(prefix), i.file_size, i.compress_size) for i in entries),
                key=lambda row: (-row[2], row[0]),
            )
            rows = [f"{name}\t{raw}\t{compressed}" for name, raw, compressed in ranking[:20]]
            printed = [line for line in output.splitlines() if "\t" in line][1:]
            check(
                f"公开真实 ZIP 中 {M.EXPECTED_MARKET_ENTRIES} 个运行文件逐字节正常，Top 20、{M.EXPECTED_STAGE_FILES} 文件和实际字节准确",
                len(entries) == M.EXPECTED_MARKET_ENTRIES
                and runtime == M.market_files(public_files)
                and required_runtime <= runtime.keys()
                and not {"tests/test_asset_packs.py", "tests/test_multilang_core.py"}
                & runtime.keys()
                and printed == rows
                and f"{public_sha} | stage {M.EXPECTED_STAGE_FILES} | 市场 {M.EXPECTED_MARKET_ENTRIES} | ZIP {public_zip.stat().st_size} B"
                in output
                and public_zip.stat().st_size <= 16_000_000,
                output,
            )
            before = public_zip.read_bytes()
            with (
                patch.object(M, "ROOT", public_repo),
                patch.object(M, "verify_release_wheels", return_value=100),
                patch.object(
                    sys,
                    "argv",
                    [
                        str(MK),
                        "--github-archive",
                        "--public-checkout",
                        "--budget-bytes",
                        str(len(before) - 1),
                        "--enforce-budget",
                        str(public_zip),
                    ],
                ),
                redirect_stdout(io.StringIO()),
            ):
                check_rc = M.main()
            unsafe = public_repo / "main.py"
            with (
                patch.object(M, "ROOT", public_repo),
                patch.object(M, "verify_release_wheels", return_value=100),
                patch.object(
                    sys, "argv", [str(MK), "--github-archive", "--public-checkout", str(unsafe)]
                ),
                redirect_stdout(io.StringIO()),
            ):
                unsafe_rc = M.main()
            check(
                "公开 checkout 拒绝严格超限和仓内输出，已有内容逐字节保留",
                check_rc != 0
                and unsafe_rc != 0
                and before == public_zip.read_bytes()
                and unsafe.read_bytes() == b"uncommitted",
            )
        with patch.object(
            sys, "argv", [str(MK), "--github-archive", "--public-checkout", str(public_zip)]
        ):
            check("私有构建树拒绝公开 checkout 模式", M.main() != 0)

        stage_dir = Path(temp) / "stage"
        stage_dir.mkdir()
        refused_zip = Path(temp) / "refused.zip"
        with (
            patch.object(M, "OSS_DIR", stage_dir),
            patch.object(sys, "argv", [str(MK), "--github-archive", str(refused_zip)]),
            patch.object(
                S, "local_gates", return_value=(False, ["stage 与 HEAD 字节不符"])
            ) as gate,
        ):
            result = M.main()
        check(
            "  GitHub 归档命令复用同步闸门，拒绝未通过对拍的 stage",
            gate.call_args is not None
            and gate.call_args.args == ({}, ROOT, S.candidate_sha(ROOT))
            and result != 0
            and not refused_zip.exists(),
        )

        for name, content in {**archive_input, ".git/config": b"metadata"}.items():
            file = stage_dir / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(content)
        cli_zip = Path(temp) / "cli.zip"
        stage_main = stage_dir / "main.py"
        original_main = archive_input["main.py"]
        replacement_main = original_main.replace(b"1", b"2")

        def mutate_stage(_files, _root, _commit):
            stage_main.write_bytes(replacement_main)
            return True, []

        with (
            patch.object(M, "OSS_DIR", stage_dir),
            patch.object(S, "local_gates", return_value=(True, [])),
            patch.object(S, "expected_stage", return_value=archive_input),
            patch.object(M, "_seed_problems", return_value=[]),
            patch.object(M, "EXPECTED_STAGE_FILES", len(archive_input)),
            patch.object(M, "EXPECTED_MARKET_ENTRIES", len(archive_keep)),
            patch.object(M, "verify_release_wheels", return_value=100) as pypi_check,
        ):
            with patch.object(sys, "argv", [str(MK), "--github-archive", str(cli_zip)]):
                result = M.main()
            check(
                "  GitHub 归档命令跳过 stage 的 .git 元数据",
                result == 0
                and cli_zip.is_file()
                and cli_zip.read_bytes() == archive_path.read_bytes(),
                f"退出码 {result}",
            )

            raced_zip = Path(temp) / "raced.zip"
            with (
                patch.object(sys, "argv", [str(MK), "--github-archive", str(raced_zip)]),
                patch.object(S, "local_gates", side_effect=mutate_stage),
            ):
                result = M.main()
            check(
                "  GitHub 归档只采用闸门已校验的内存快照",
                result == 0
                and raced_zip.read_bytes() == cli_zip.read_bytes()
                and stage_main.read_bytes() == replacement_main
                and pypi_check.call_args.args == (archive_keep[M.MANIFEST_PATH],),
                f"退出码 {result}",
            )
            stage_main.write_bytes(original_main)
            prior_archive = cli_zip.read_bytes()
            with (
                patch.object(sys, "argv", [str(MK), "--github-archive", str(cli_zip)]),
                patch.object(M, "verify_release_wheels", side_effect=ValueError("PyPI HTTP 503")),
            ):
                check(
                    "PyPI 对拍失败阻断市场归档并保留已有输出",
                    M.main() == 1 and cli_zip.read_bytes() == prior_archive,
                )

            flat = Path(temp) / "flat.zip"
            with patch.object(sys, "argv", [str(MK), str(flat)]):
                check("平铺正式包可回读", M.main() == 0)
                with ZipFile(flat) as z:
                    check(
                        "平铺路径和内容与运行清单一致",
                        {n: z.read(n) for n in z.namelist()} == archive_keep,
                    )
                old_hash = hashlib.sha256(flat.read_bytes()).digest()
                renamed = stage_main.with_name("other.py")
                stage_main.rename(renamed)
                check(
                    "平铺同数量但入口改名：拒绝且保留正式包",
                    M.main() != 0 and hashlib.sha256(flat.read_bytes()).digest() == old_hash,
                )
                renamed.rename(stage_main)
                outside = Path(temp) / "outside.py"
                stage_main.rename(outside)
                stage_main.symlink_to(outside)
                check(
                    "平铺包拒绝链接且保留原归档",
                    M.main() != 0 and hashlib.sha256(flat.read_bytes()).digest() == old_hash,
                )
                stage_main.unlink()
                outside.rename(stage_main)
                approved_main = stage_main.read_bytes()
                stage_main.write_bytes(approved_main + b"# \xff")
                check(
                    "平铺包拒绝损坏文本且保留原归档",
                    M.main() != 0 and hashlib.sha256(flat.read_bytes()).digest() == old_hash,
                )
                stage_main.write_bytes(approved_main)
                write_entry = ZipFile.writestr

                def fail_midway(archive, entry, data):
                    if archive.namelist():
                        raise OSError("模拟写入中断")
                    return write_entry(archive, entry, data)

                with patch.object(ZipFile, "writestr", fail_midway):
                    check(
                        "平铺写入中途失败：非零退出且正式包哈希不变",
                        M.main() != 0 and hashlib.sha256(flat.read_bytes()).digest() == old_hash,
                    )

            output_link = Path(temp) / "linked.zip"
            output_link.symlink_to(stage_main)
            for label, unsafe_output in (
                ("直接路径", stage_main),
                ("软链接", output_link),
            ):
                with patch.object(sys, "argv", [str(MK), "--github-archive", str(unsafe_output)]):
                    result = M.main()
                check(
                    f"  GitHub 归档命令拒绝通过{label}覆盖 stage",
                    result != 0
                    and stage_main.read_bytes() == original_main
                    and output_link.is_symlink(),
                    f"退出码 {result}",
                )

else:
    print("[SKIP] 没有 scripts/make_market_zip.py")

# ---------------------------------------------------------------------------
# 12. 硬规矩：远端树必须**按 commit sha 取**（分支引用有缓存，2026-09-26 实测）
# ---------------------------------------------------------------------------
ssrc = SYNC.read_text(encoding="utf-8")
check(
    "★ 闸门：不再按分支名读 tree（/trees/{BRANCH}）", "/git/trees/{BRANCH}?recursive=1" not in ssrc
)
check(
    "★ 闸门：先取 ref→commit sha→tree sha 再读 tree",
    "/git/commits/{head}" in ssrc
    and 'commit["tree"]["sha"]' in ssrc
    and "/git/trees/{tree_sha}?recursive=1" in ssrc,
)
check(
    "★ 闸门：检查 truncated（截断的树会让差异清单失真，宁拒不假）",
    '"truncated"' in ssrc and "截断" in ssrc,
)
psrc = (
    ROOT
    / ".zcode"
    / "skills"
    / "astrbot-server-triage"
    / "scripts"
    / "automations"
    / "publish_community_snapshot.py"
)
if psrc.is_file():
    ptxt = psrc.read_text(encoding="utf-8")
    check(
        "★ 发布器：同样按 sha 读 tree + truncated 检查",
        "/git/trees/{BRANCH}?recursive=1" not in ptxt
        and 'commit["tree"]["sha"]' in ptxt
        and "truncated" in ptxt,
    )

# ---------------------------------------------------------------------------
# 随包种子校验与运行期判据一致
# ---------------------------------------------------------------------------
# 判据与运行期同源：效价 = epoch+floor((now-epoch)/period)*period 窗口；
# 言录使 = expiry <= now。过期必须拦（无 bypass），新鲜必须放行。
import json as _json  # noqa: E402
from datetime import datetime as _dt, timezone as _tz  # noqa: E402
import importlib.util as _ilu  # noqa: E402

_SPEC = _ilu.spec_from_file_location("package_release", ROOT / "dist" / "package_release.py")
_PR = _ilu.module_from_spec(_SPEC) if _SPEC and _SPEC.loader else None
if _PR is not None:
    _SPEC.loader.exec_module(_PR)  # 只加载模块，不跑 main()
    with tempfile.TemporaryDirectory() as directory:
        base = Path(directory)
        root, stage = base / "source", base / "stage"
        (root / "core").mkdir(parents=True)
        (root / "core/._extra").mkdir()
        for name in ("table.json", "._table.json", "._extra/file.json"):
            (root / "core" / name).write_bytes(b"{}")
        with (
            patch.object(_PR, "ROOT", root),
            patch.object(_PR, "STAGE", stage),
            patch.object(_PR, "_OSS_MODE", True),
        ):
            _PR.copy_clean()
            check(
                "公开 stage 排除各层 AppleDouble 并保留正本",
                set(S.stage_files(stage)) == {"core/table.json"},
            )
            target = base / "other.json"
            target.write_bytes(b"{}")
            (root / "core/linked.json").symlink_to(target)
            try:
                _PR.copy_clean()
            except RuntimeError as exc:
                refused = "符号链接" in str(exc)
            else:
                refused = False
            check(
                "源树中的链接在替换 stage 前拒绝",
                refused and not (stage / "core/linked.json").exists(),
            )
        (stage / "core/link").symlink_to(target)
        try:
            S.stage_files(stage)
        except (RuntimeError, ValueError, OSError):
            refused = True
        else:
            refused = False
        check("同步快照不读取链接目标", refused)
    with tempfile.TemporaryDirectory() as folder:
        stage = Path(folder)
        for raw in (b"valid prefix\xff", "配置".encode("utf-16-le") + b"\0\0"):
            (stage / "sample.md").write_bytes(raw)
            check("不可按 UTF-8 文本审查的成员拒绝发布", bool(_PR.scan_sensitive(stage)))
        (stage / "sample.md").write_text("资料 & 配置", encoding="utf-8")
        check("UTF-8 正常时允许同一路径", not _PR.scan_sensitive(stage))
        (stage / "sample.js").write_text("// " + _PR.SENSITIVE_TERMS[0], encoding="utf-8")
        check("可解码的脚本资源同样检查公开文本", bool(_PR.scan_sensitive(stage)))
        check("脚本资源损坏编码也拒绝", bool(_PR.public_file_problems("sample.js", b"\xff")))
        home_path = "/".join(("", "Users", "test-account", "sample"))
        check(
            "清理本机目录且保留普通网址",
            bool(_PR.public_text_problems("guide.md", home_path))
            and not _PR.public_text_problems("guide.md", "https://example.org/users/sample"),
        )

    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder)
        stage, output = base / "stage", base / "package.zip"
        cache = stage / ".git/hooks/__pycache__/hook.pyc"
        cache.parent.mkdir(parents=True)
        cache.write_bytes(b"hook")
        _mk(stage, ["main.py"], b"pass\n")
        _mk(stage, ["core/__pycache__/item.pyc"], b"cache")
        with patch.object(_PR, "STAGE", stage), patch.object(_PR, "OUT", output):
            _PR.compile_check()
            check(
                "编译检查保留 Git 钩子缓存并清理运行缓存",
                cache.is_file() and not (stage / "core/__pycache__").exists(),
            )
            with (
                patch.object(_PR, "_OSS_MODE", True),
                patch.object(_PR, "EXPECTED_OSS_STAGE_FILES", 1),
            ):
                _PR.make_zip()
                with ZipFile(output) as archived:
                    check("安装归档只含运行文件", archived.namelist() == ["stage/main.py"])
                approved = output.read_bytes()
                (stage / "main.py").write_bytes(b"\xff")
                try:
                    _PR.make_zip()
                except SystemExit:
                    refused = True
                else:
                    refused = False
                check(
                    "安装归档回读拒绝损坏文本且保留旧包",
                    refused and output.read_bytes() == approved,
                )
        source, external = base / "source", base / "external"
        source.mkdir()
        (external / "stage").mkdir(parents=True)
        _mk(external / "stage", ["previous"], b"ok")
        (source / "dist").symlink_to(external, target_is_directory=True)
        with patch.object(_PR, "ROOT", source), patch.object(_PR, "STAGE", source / "dist/stage"):
            try:
                _PR.copy_clean()
            except SystemExit:
                refused = True
            else:
                refused = False
            check(
                "开源目录的上级为链接时保留原目标",
                refused and (external / "stage/previous").is_file(),
            )
    _NOW = _dt(2026, 9, 29, 12, 0, tzinfo=_tz.utc)
    _SEED = {
        "tenet": {
            "mode": "refresh_only",
            "epoch": "2026-09-12T00:00:00+00:00",
            "period_hours": 96,
            "items": [{"en": f"Tenet {i}", "cn": f"信条{i}"} for i in range(5)],
        },
        "coda": {
            "mode": "batch_cycle",
            "epoch": "2026-09-13T00:00:00+00:00",
            "period_hours": 96,
            "anchor_idx": 0,
            "batch_label": ["A", "B"],
            "batches": [
                [{"en": f"Coda {i}-{j}", "cn": f"终幕{i}-{j}"} for j in range(7)] for i in range(2)
            ],
        },
    }
    _FRESH_ROT = _json.dumps(_SEED)
    _STALE_ROT = _json.dumps(
        {
            **_SEED,
            "tenet": {
                **_SEED["tenet"],
                "valence_snapshot": "2026-09-20T01:00:00+00:00",
                "valence_source": "fixture",
            },
        }
    )
    _ACR_SEED = {
        "_en_catalog": {
            "Orokin Reactor": {"name": "奥罗金反应堆蓝图", "price": 20},
            "Orokin Catalyst": {"name": "奥罗金催化剂蓝图", "price": 20},
            "Exilus Warframe Adapter": {"name": "战甲特殊功能槽连接器", "price": 20},
            "Exilus Weapon Adapter": {"name": "武器特殊功能槽连接器", "price": 20},
            "Primary Arcane Adapter": {"name": "主要武器赋能槽连接器", "price": 25},
            "Secondary Arcane Adapter": {"name": "次要武器赋能槽连接器", "price": 25},
            "Forma": {"name": "Forma 蓝图", "price": 10},
            "Melee Riven Mod": {"name": "近战裂罅 MOD", "price": 15},
            "Pistol Riven Mod": {"name": "手枪裂罅 MOD", "price": 15},
            "Rifle Riven Mod": {"name": "步枪裂罅 MOD", "price": 15},
            "Kitgun Riven Mod": {"name": "射枪裂罅 MOD", "price": 15},
            "Zaw Riven Mod": {"name": "佐作裂罅 MOD", "price": 15},
            "Shotgun Riven Mod": {"name": "霰弹枪裂罅 MOD", "price": 15},
            "Companion Weapon Riven Mod": {"name": "同伴裂罅 MOD", "price": 20},
            "10,000 Kuva": {"name": "赤毒", "qty": 10000, "price": 10},
        },
        "_catalog_price_source": "wiki《Acrithis》页 offeringsBox 标价（2026-09-21 抓取），苦栓",
        "_reset_rule": "每周一 00:00 UTC 轮换（wiki《Acrithis》页实时口径）",
        "_过期口径": "expiry 为 UTC；卡面展示换算北京时间",
        "_zh_official_notes": {
            "Amp Arcane Adapter": "增幅器赋能槽连接器",
            "Primary Arcane Adapter": "主要武器赋能槽连接器",
            "Secondary Arcane Adapter": "次要武器赋能槽连接器",
            "Melee Arcane Adapter": "近战武器赋能槽连接器",
            "Archgun Arcane Adapter": "曲翼枪械赋能槽连接器",
        },
    }
    _FRESH_ACR = _json.dumps(_ACR_SEED)
    _STALE_ACR = _json.dumps({**_ACR_SEED, "expiry": None})

    with tempfile.TemporaryDirectory() as _td:
        _T = Path(_td)

        def _w(name, text):
            p = _T / name
            p.write_text(text, encoding="utf-8")
            return p

        _ok = _PR.seed_freshness_problems(
            now=_NOW,
            rot_path=_w("r_fresh.json", _FRESH_ROT),
            acr_path=_w("a_fresh.json", _FRESH_ACR),
        )
        _bad = _PR.seed_freshness_problems(
            now=_NOW,
            rot_path=_w("r_stale.json", _STALE_ROT),
            acr_path=_w("a_stale.json", _STALE_ACR),
        )
        check("★ 种子闸门：新鲜放行（零问题）", _ok == [], str(_ok))
        check(
            "★ 种子闸门：动态残留与言录使过期均拦截",
            len(_bad) >= 3 and any("效价" in b for b in _bad) and any("言录使" in b for b in _bad),
            str(_bad),
        )
        # 边界：快照恰落窗口起 → 不算过期（< 严格小于）
        _edge = _PR.seed_freshness_problems(
            now=_NOW,
            rot_path=_w(
                "r_edge.json",
                _FRESH_ROT.replace("2026-09-29T00:06:05+00:00", "2026-09-29T00:00:00+00:00"),
            ),
            acr_path=_w("a_fresh2.json", _FRESH_ACR),
        )
        check("★ 种子闸门：骨架不依赖快照时刻", _edge == [], str(_edge))

    # 镜像判据（scripts/make_market_zip 的回退实现）与实际一致
    _SPEC2 = _ilu.spec_from_file_location(
        "make_market_zip", ROOT / "scripts" / "make_market_zip.py"
    )
    _MMZ = _ilu.module_from_spec(_SPEC2) if _SPEC2 and _SPEC2.loader else None
    if _MMZ is not None:
        _SPEC2.loader.exec_module(_MMZ)

        def _market_seed_check(rot, acr):
            return _MMZ._seed_problems(
                {
                    "core/data/rotations.json": rot.read_bytes(),
                    "core/data/de/acrichis_week.json": acr.read_bytes(),
                    "core/data/de/natahgasa_week.json": (
                        ROOT / "core/data/de/natahgasa_week.json"
                    ).read_bytes(),
                    "core/data/asset_packs.json": b'{"schema":1,"packs":[]}',
                }
            )

        with tempfile.TemporaryDirectory() as _td2:
            _T2 = Path(_td2)
            _r1 = _T2 / "r.json"
            _r1.write_text(_FRESH_ROT, encoding="utf-8")
            _a1 = _T2 / "a.json"
            _a1.write_text(_FRESH_ACR, encoding="utf-8")
            _r2 = _T2 / "r2.json"
            _r2.write_text(_STALE_ROT, encoding="utf-8")
            _a2 = _T2 / "a2.json"
            _a2.write_text(_STALE_ACR, encoding="utf-8")
            _mf = _market_seed_check(_r1, _a1)
            _assets = {
                "core/data/rotations.json": _r1.read_bytes(),
                "core/data/de/acrichis_week.json": _a1.read_bytes(),
                "core/data/de/natahgasa_week.json": (
                    ROOT / "core/data/de/natahgasa_week.json"
                ).read_bytes(),
                "core/data/asset_packs.json": b'{"schema":1,"packs":[{"pack_id":"broken"}]}',
            }
            check(
                "市场静态校验阻断缺少发布清单或描述符非法",
                len(_MMZ._seed_problems(_assets)) == 1
                and "invalid_manifest" in _MMZ._seed_problems(_assets)[0]
                and "asset_packs.json"
                in _MMZ._seed_problems(
                    {
                        key: data
                        for key, data in _assets.items()
                        if key != "core/data/asset_packs.json"
                    }
                )[0],
            )
            _mb = _market_seed_check(_r2, _a2)
            check(
                "★ 种子闸门：镜像判据与真源一致（fresh/stale 两向）",
                _mf == _ok and len(_mb) == len(_bad),
                f"{_mf!r} / {_mb!r}",
            )
        with tempfile.TemporaryDirectory() as _stage_tmp:
            from contextlib import redirect_stdout
            from io import StringIO

            _stage = Path(_stage_tmp) / "stage"
            _zip = Path(_stage_tmp) / "existing.zip"
            _zip.write_bytes(b"original")
            _rotfile = _stage / "core/data/rotations.json"
            _acrfile = _stage / "core/data/de/acrichis_week.json"
            _acrfile.parent.mkdir(parents=True)
            _acrfile.write_text(_FRESH_ACR)
            (_stage / "core/data/de/natahgasa_week.json").write_bytes(
                (ROOT / "core/data/de/natahgasa_week.json").read_bytes()
            )
            _dirty = _json.loads(_FRESH_ROT)
            _dirty["tenet"]["items"][0].update(element="Heat", bonus=40)
            _rotfile.write_text(_json.dumps(_dirty))
            with (
                patch.object(_MMZ, "OSS_DIR", _stage),
                patch.object(sys, "argv", [str(MK), str(_zip)]),
                redirect_stdout(StringIO()) as _log,
            ):
                _rc = _MMZ.main()
            check(
                "平铺归档直接拒绝 stage 的动态效价，保留原有输出",
                _rc == 1
                and "种子新鲜度闸门" in _log.getvalue()
                and _zip.read_bytes() == b"original",
            )
        # 每个拒绝原因分别走包装与独立市场入口，避免只测组合故障。
        for _case in (
            "bonus",
            "snapshot",
            "missing_items",
            "bad_epoch",
            "bad_json",
            "acrichis_expired",
        ):
            _value = _json.loads(_FRESH_ROT)
            if _case == "bonus":
                _value["tenet"]["items"][0]["bonus"] = 40
            elif _case == "snapshot":
                _value["coda"]["valence_snapshot"] = "2026-09-29T00:00:00+00:00"
            elif _case == "missing_items":
                del _value["tenet"]["items"]
            elif _case == "bad_epoch":
                _value["coda"]["epoch"] = "broken"
            with tempfile.TemporaryDirectory() as _case_dir:
                _cr = Path(_case_dir) / "rot.json"
                _ca = Path(_case_dir) / "acr.json"
                _cr.write_text(
                    "{bad" if _case == "bad_json" else _json.dumps(_value), encoding="utf-8"
                )
                _ca.write_text(
                    _STALE_ACR if _case == "acrichis_expired" else _FRESH_ACR, encoding="utf-8"
                )
                _pp = _PR.seed_freshness_problems(_NOW, _cr, _ca)
                _mp = _market_seed_check(_cr, _ca)
                check(f"包装与独立市场拒绝{_case}", bool(_pp) and bool(_mp), f"{_pp} / {_mp}")
        for _acr_case in (
            "items",
            "expiry",
            "observed",
            "source",
            "catalog",
            "price",
            "name",
            "rule",
            "notes",
        ):
            _acr_bad = _json.loads(_FRESH_ACR)
            _first = next(iter(_acr_bad["_en_catalog"]))
            if _acr_case in ("items", "expiry", "observed", "source"):
                _acr_bad[_acr_case] = None
            elif _acr_case == "catalog":
                del _acr_bad["_en_catalog"][_first]
            elif _acr_case == "price":
                _acr_bad["_en_catalog"][_first]["price"] = 0
            elif _acr_case == "name":
                _acr_bad["_en_catalog"][_first]["name"] = ""
            elif _acr_case == "rule":
                _acr_bad["_reset_rule"] = "每天"
            else:
                _acr_bad["_zh_official_notes"] = {}
            with tempfile.TemporaryDirectory() as _td:
                _rp, _ap = Path(_td) / "rot.json", Path(_td) / "acr.json"
                _rp.write_text(_FRESH_ROT, encoding="utf-8")
                _ap.write_text(_json.dumps(_acr_bad), encoding="utf-8")
                _pp = _PR.seed_freshness_problems(_NOW, _rp, _ap)
                _mp = _market_seed_check(_rp, _ap)
                check(
                    f"言录使静态{_acr_case}两打包入口同源拒绝", bool(_pp) and _pp == _mp, str(_pp)
                )
else:
    check("种子闸门：dist/ 不在场时跳过（开源包环境）", True)

# ★ 2026-10-15：剥离块接缝空行（开源件 main.py 曾因此过不了 ruff format --check）—— 双向验证
if _PR is not None:
    _cls = "class A:\n    x = 1\n\n    # 私有起\n    y = 2\n    # 私有止\n\n    z = 3\n"
    _got = _PR._drop_block(_cls, "# 私有起", "# 私有止", "t")
    check(
        "剥离接缝（缩进体内）：两空行合成一个",
        _got == "class A:\n    x = 1\n\n    z = 3\n",
        repr(_got),
    )
    _mod = "import a\n\n# 私有起\nimport b\n# 私有止\n\n\ndef f():\n    pass\n"
    _got = _PR._drop_block(_mod, "# 私有起", "# 私有止", "t")
    check(
        "剥离接缝（模块级）：顶格定义前的空行不动",
        _got == "import a\n\n\n\ndef f():\n    pass\n",
        repr(_got),
    )
    _one = "class A:\n    x = 1\n\n    import_private = 1\n\n    z = 3\n"
    _got = _PR._drop_block(_one, "import_private", "import_private", "t")
    check("剥离接缝（单行块）：同样合并", _got == "class A:\n    x = 1\n\n    z = 3\n", repr(_got))


# 限仓App认证真实入口：假helper子进程 + 内存HTTPS协议处理器，不调用真实凭据/网络。
def _app_auth_checks():
    import contextlib
    import importlib.util
    import io
    import json
    import os
    import subprocess
    from email.message import Message
    from unittest.mock import patch
    from urllib.response import addinfourl

    import github_app_auth as A

    public = "skyti1437/Warframe-SDJK-Bot"
    private_repos = [repo for repo in A.HELPERS if repo != public]
    check("认证固定两仓与专用helper映射（仓数）", len(A.HELPERS) == 2 and len(private_repos) == 1)
    private = private_repos[0]
    secret = "ghs_TEST_ONLY_" + "opaque-JWT_" * 65 + ".segment.signature"
    now = [2_000_000_000]
    check(
        "认证固定两仓与专用helper映射",
        A.HELPERS
        == {
            private: "~/.local/bin/git-credential-wf-github-app",
            public: "~/.local/bin/git-credential-wf-release-app",
        },
    )
    real_builder = A.urllib.request.build_opener

    with tempfile.TemporaryDirectory(prefix="wf-api-auth-") as folder:
        base = Path(folder)
        log = base / "helper-calls.jsonl"
        output = base / "helper-output.txt"
        error_output = base / "helper-stderr.txt"
        exit_code = base / "helper-exit.txt"
        output.write_text(
            f"username=x-access-token\npassword={secret}\npassword_expiry_utc={now[0] + 3600}\n\n"
        )
        error_output.write_text("")
        exit_code.write_text("0")
        helper = base / "fixture-helper"
        # 保留虚拟环境解释器的完整路径，包含空格时也要运行同一份离线桩。
        helper.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} -I -B "$0.py" "$@"\n')
        helper.with_suffix(".py").write_text(
            "import sys,json\nfrom pathlib import Path\n"
            + "context=sys.stdin.read(20000)\n"
            + "with Path("
            + repr(str(log))
            + ").open('a') as file: file.write(json.dumps({'argv':sys.argv[1:],'context':context})+'\\n')\n"
            + "sys.stdout.write(Path("
            + repr(str(output))
            + ").read_text())\n"
            + "sys.stderr.write(Path("
            + repr(str(error_output))
            + ").read_text())\n"
            + "raise SystemExit(int(Path("
            + repr(str(exit_code))
            + ").read_text()))\n"
        )
        helper.chmod(0o700)
        http_calls = []
        response_mode = ["ok"]

        class FixtureHTTPS(A.urllib.request.HTTPSHandler):
            def https_open(self, req):
                http_calls.append(
                    (
                        req.get_method(),
                        req.full_url,
                        req.get_header("Authorization") == "Bearer " + secret,
                    )
                )
                if response_mode[0] == "exception":
                    raise RuntimeError(secret)
                headers = Message()
                code, body = 200, {"ok": True}
                if response_mode[0] == "redirect":
                    headers["Location"] = "https://elsewhere.invalid/" + secret
                    code = 302
                elif response_mode[0] == "error":
                    code, body = 403, {"message": secret, "authorization": secret}
                elif response_mode[0] == "echo":
                    body = {"echo": secret, secret: {"token": secret}}
                response = addinfourl(
                    io.BytesIO(json.dumps(body).encode()), headers, req.full_url, code
                )
                response.msg = "fixture"
                return response

        def build(*handlers):
            return real_builder(
                *[
                    FixtureHTTPS()
                    if isinstance(handler, A.urllib.request.HTTPSHandler)
                    else handler
                    for handler in handlers
                ]
            )

        def helper_calls():
            return (
                [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
            )

        with (
            patch.dict(A.HELPERS, {public: str(helper), private: str(helper)}, clear=True),
            patch.object(A.time, "time", side_effect=lambda: now[0]),
            patch.object(A.urllib.request, "build_opener", side_effect=build),
            patch.object(S, "_AUTH", A.RepositoryAPI(public)),
        ):
            result = S.api("GET", f"/repos/{public}/git/ref/heads/main", tries=1)
            check(
                "公开同步真实API入口使用专用helper且成功",
                result == (200, {"ok": True})
                and helper_calls()[-1]
                == {
                    "argv": ["get"],
                    "context": f"protocol=https\nhost=github.com\npath={public}.git\n\n",
                }
                and http_calls[-1][2],
            )
            S.api("GET", f"/repos/{public}/git/refs/heads/bot-data", tries=1)
            check(
                "公开仓bot-data分支兼容且未过期令牌复用",
                len(helper_calls()) == 1 and http_calls[-1][1].endswith("/heads/bot-data"),
            )
            now[0] += 3550
            output.write_text(
                f"username=x-access-token\npassword={secret}\npassword_expiry_utc={now[0] + 3600}\n\n"
            )
            S.api("GET", f"/repos/{public}/git/ref/heads/main", tries=1)
            check("带expiry的令牌提前60秒重新签发", len(helper_calls()) == 2)

            count = len(helper_calls())
            for bad in (
                f"/repos/{private}/git/ref/heads/main",
                f"/repos/{public}-other",
                "https://api.github.com/repos/skyti1437/Warframe-SDJK-Bot",
                "https://elsewhere.invalid/x",
                f"/repos/{public}/../bot",
                f"/repos/{public}/%2e%2e/bot",
                f"/repos/{public}/\\..\\bot",
                f"/repos/{public}#x",
            ):
                result = S.api("GET", bad, tries=1)
                check(
                    "跨仓/绝对URL/路径穿越在取凭据前拒绝",
                    result[0] == 0 and len(helper_calls()) == count,
                )
            try:
                A.RepositoryAPI("skyti1437/other")
                check("未知仓库拒绝", False)
            except A.AppAuthError:
                check("未知仓库拒绝", True)

            # 私有API备用通道导入无副作用；实际API调用才取bot helper。
            spec = importlib.util.spec_from_file_location(
                "isolated_private_api", ROOT / "dist/api_push_private.py"
            )
            module = importlib.util.module_from_spec(spec)
            with (
                patch.object(A.subprocess, "run", side_effect=AssertionError("导入不得调用helper")),
                patch.object(sys, "argv", ["isolated-private"]),
            ):
                spec.loader.exec_module(module)
            check(
                "私有API导入离线无副作用且ROOT按文件定位",
                module.ROOT == ROOT and module.DRY is True and module._AUTH._cached is None,
            )
            output.write_text(f"username=x-access-token\npassword={secret}\n\n")
            count = len(helper_calls())
            first = module.api("GET", f"/repos/{private}/git/ref/heads/main")
            second = module.api("GET", f"/repos/{private}/git/ref/heads/main")
            check(
                "旧bot helper没有expiry时每次API均获取新令牌",
                first == second == {"ok": True}
                and len(helper_calls()) == count + 2
                and all(f"path={private}.git\n" in row["context"] for row in helper_calls()[-2:]),
            )
            try:
                module.api("GET", f"/repos/{public}/git/ref/heads/main")
                check("私有API备用入口拒绝公开仓作用域", False)
            except SystemExit as exc:
                check("私有API备用入口拒绝公开仓作用域且不泄密", secret not in str(exc))

            bad_outputs = [
                "quit=true\n\n",
                f"username=x-access-token\npassword={secret}\npassword=duplicate\n\n",
                "username=x-access-token\npassword=\n\n",
                "username=x-access-token\npassword=with space\n\n",
                "username=x-access-token\npassword=with\x00control\n\n",
                "username=x-access-token\npassword=with\rcontrol\n\n",
                f"username=other\npassword={secret}\n\n",
                f"username=x-access-token\npassword={secret}\npassword_expiry_utc=0\n\n",
                f"username=x-access-token\npassword={secret}\npassword_expiry_utc={now[0] + 30}\n\n",
                f"username=x-access-token\npassword={secret}\n\nextra=value\n",
                "username=x-access-token\npassword=" + "x" * (A.TOKEN_LIMIT + 1) + "\n\n",
                "x" * (A.HELPER_OUTPUT_LIMIT + 1),
            ]
            for raw in bad_outputs:
                output.write_text(raw)
                capture_out, capture_err = io.StringIO(), io.StringIO()
                with (
                    contextlib.redirect_stdout(capture_out),
                    contextlib.redirect_stderr(capture_err),
                ):
                    result = A.RepositoryAPI(public).api("GET", f"/repos/{public}", tries=1)
                check(
                    "坏helper协议失败关闭且不泄露原文",
                    result[0] == 0
                    and secret not in repr(result)
                    and not capture_out.getvalue()
                    and not capture_err.getvalue(),
                )
            output.write_text(f"username=x-access-token\npassword={secret}\n\n")
            error_output.write_text(secret)
            exit_code.write_text("1")
            result = A.RepositoryAPI(public).api("GET", f"/repos/{public}", tries=1)
            check("helper异常stdout/stderr不得泄露", result[0] == 0 and secret not in repr(result))
            error_output.write_text("")
            exit_code.write_text("0")
            with patch.dict(A.HELPERS, {public: str(base / "absent-helper")}):
                result = A.RepositoryAPI(public).api("GET", f"/repos/{public}", tries=1)
                check("缺helper不借用其它认证", result[0] == 0 and secret not in repr(result))
            for mode in ("redirect", "exception", "error", "echo"):
                response_mode[0] = mode
                http_calls.clear()
                result = A.RepositoryAPI(public).api("GET", f"/repos/{public}", tries=1)
                check(
                    "HTTP重定向/异常/回显均不泄露认证",
                    secret not in repr(result)
                    and all(url.startswith("https://api.github.com/") for _, url, _ in http_calls)
                    and len(http_calls) == 1
                    and (result[0] == 200 if mode == "echo" else result[0] in {0, 403}),
                )

    # 旧askpass无论提示内容均不能提供认证。
    for prompt in ("Username", "Password", "arbitrary"):
        result = subprocess.run(
            ["/bin/sh", str(ROOT / "dist/git_askpass.sh"), prompt],
            capture_output=True,
            text=True,
            check=False,
        )
        check(
            "旧askpass恒失败且stdout为空",
            result.returncode != 0 and result.stdout == "" and "helper" in result.stderr,
        )

    # wrapper只在临时树跑假构建/同步脚本，不执行真实发布器。
    with tempfile.TemporaryDirectory(prefix="wf-publish-wrapper-") as folder:
        base = Path(folder)
        (base / "dist").mkdir()
        wrapper = base / "dist/publish_opensource.sh"
        wrapper.write_text((ROOT / "dist/publish_opensource.sh").read_text())
        log = base / "calls.jsonl"
        fake = (
            "import json,sys,os\nfrom pathlib import Path\n"
            + "with Path("
            + repr(str(log))
            + ").open('a') as file: file.write(json.dumps({'script':Path(__file__).name,'args':sys.argv[1:],'py':sys.executable})+'\\n')\n"
            + "raise SystemExit(int(os.environ.get('FIXTURE_BUILD_EXIT','0')) if Path(__file__).name=='package_release.py' else 0)\n"
        )
        for name in ("package_release.py", "sync_opensource.py"):
            (base / "dist" / name).write_text(fake)
        bin_dir = base / "bin"
        bin_dir.mkdir()
        (bin_dir / "python3.12").symlink_to(sys.executable)
        invalid = base / "invalid-python"
        invalid.write_text("#!/bin/sh\nexit 1\n")
        invalid.chmod(0o700)
        env = {
            "HOME": str(base),
            "PATH": str(bin_dir) + ":/usr/bin:/bin",
            "PYTHONDONTWRITEBYTECODE": "1",
        }

        def wrapper_run(args=(), override=None, build_exit=0):
            if log.exists():
                log.unlink()
            current = {**env, "FIXTURE_BUILD_EXIT": str(build_exit)}
            if override is not None:
                current["WARFRAME_TEST_PY"] = override
            result = subprocess.run(
                ["/bin/sh", str(wrapper), *args],
                env=current,
                capture_output=True,
                text=True,
                check=False,
            )
            calls = (
                [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
            )
            return result, calls

        result, calls = wrapper_run(override=sys.executable)
        check(
            "发行wrapper显式合格解释器且默认仅构建不发布",
            result.returncode == 0 and [row["script"] for row in calls] == ["package_release.py"],
        )
        result, calls = wrapper_run(("--dry-run", "说明"), override=sys.executable)
        check(
            "发行wrapper --dry-run不添加发布授权",
            result.returncode == 0
            and [row["script"] for row in calls] == ["package_release.py", "sync_opensource.py"]
            and all("--yes" not in row["args"] for row in calls),
        )
        result, calls = wrapper_run(("--push", "说明"), override=sys.executable)
        check(
            "发行wrapper只有显式--push传--yes",
            result.returncode == 0 and "--yes" in calls[-1]["args"],
        )
        result, calls = wrapper_run(("--push",), override=str(invalid))
        check(
            "发行wrapper拒绝显式错误解释器且不回落",
            result.returncode != 0 and not calls and "3.10" in result.stderr,
        )
        result, calls = wrapper_run(("--push",), override=sys.executable, build_exit=2)
        check(
            "构建失败不被管道掩盖且不运行同步",
            result.returncode == 2 and [row["script"] for row in calls] == ["package_release.py"],
        )
        result, calls = wrapper_run()
        check(
            "无显式解释器且无venv时选择合格PATH解释器", result.returncode == 0 and len(calls) == 1
        )
        (base / ".venv/bin").mkdir(parents=True)
        (base / ".venv/bin/python").symlink_to(sys.executable)
        result, calls = wrapper_run()
        check(
            "无显式解释器优先项目venv",
            result.returncode == 0 and "/.venv/bin/python" in calls[0]["py"],
        )
        result, calls = wrapper_run(override=str(invalid))
        check("即使有venv也不绕过错误的显式解释器", result.returncode != 0 and not calls)

    baseline = ROOT / ".zcode/skills/astrbot-warframe-plugin-dev/scripts/refresh_baseline.py"
    if baseline.is_file():
        spec = importlib.util.spec_from_file_location("isolated_baseline", baseline)
        module = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, {}, clear=True):
            spec.loader.exec_module(module)
        import socket
        import urllib.request

        original = {
            name: (ROOT / "core/data" / name).read_bytes()
            for name in ("rotations.json", "de/acrichis_week.json")
        }
        source_before = {
            name: (
                (ROOT / "core/data" / name).read_bytes(),
                (ROOT / "core/data" / name).stat().st_mtime_ns,
            )
            for name in original
        }
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            (base / "core/data/de").mkdir(parents=True)
            cases = (
                ("合法无值种子", None, 0),
                ("效价动态残留", ("rotations.json", lambda d: d["tenet"].update(bonus=1)), 1),
                ("效价缺骨架", ("rotations.json", lambda d: d.pop("tenet")), 1),
                ("言录使动态残留", ("de/acrichis_week.json", lambda d: d.update(items=[])), 1),
                ("言录使缺目录", ("de/acrichis_week.json", lambda d: d.pop("_en_catalog")), 1),
                ("损坏JSON", "broken", 1),
                ("缺失文件", "missing", 1),
            )
            for label, mutation, expected in cases:
                for name, content in original.items():
                    (base / "core/data" / name).write_bytes(content)
                if isinstance(mutation, tuple):
                    name, mutate = mutation
                    path = base / "core/data" / name
                    value = json.loads(path.read_text())
                    mutate(value)
                    path.write_text(json.dumps(value), encoding="utf-8")
                elif mutation == "broken":
                    (base / "core/data/rotations.json").write_bytes(b"{")
                elif mutation == "missing":
                    (base / "core/data/rotations.json").unlink()
                before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in base.rglob("*.json")}
                with (
                    patch.object(module, "REPO", base),
                    patch("subprocess.run", side_effect=AssertionError("禁止子进程")) as child,
                    patch.object(
                        urllib.request, "urlopen", side_effect=AssertionError("禁止网络")
                    ) as net,
                    patch.object(
                        socket, "socket", side_effect=AssertionError("禁止socket")
                    ) as sock,
                ):
                    result = module.main()
                check("静态种子入口：" + label, result == expected)
                check(
                    "静态种子入口不联网或启动子进程：" + label,
                    child.call_count == net.call_count == sock.call_count == 0,
                )
                check(
                    "静态种子入口字节和mtime不变：" + label,
                    before
                    == {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in base.rglob("*.json")},
                )
            check(
                "静态种子入口不改真实种子",
                source_before
                == {
                    name: (
                        (ROOT / "core/data" / name).read_bytes(),
                        (ROOT / "core/data" / name).stat().st_mtime_ns,
                    )
                    for name in original
                },
            )
    else:
        print("[SKIP] 私有基线刷新脚本不在当前分发副本")


_app_auth_checks()

# 校验开发过程署名与正常游戏、技术词的区分。负样本用转义构造，测试源文件也参与扫描。
if _PR is not None:
    for text in (
        "2026-10-25 \u7528\u6237：内部约定",
        "2026-10-25\u7528\u6237: 内部约定",
        "26-10  \u7528\u6237：内部约定",
        "\u7528\u6237要「内部视图」",
        "\u0047PT 评估",
        "\u0067pt-5 自维护性评估",
        "\u0043laude 审",
        "\u0043LAUDE 调序",
        "\u0044eepSeek",
        "\u0041stra v1.2.7 复测 P1",
        "\u0047emini 审阅",
        "\u0043odex评估",
        "\u0053ol S4",
        "由\u005aCode记录",
        "\u0057orkBuddy",
        "审核\u65b9",
        "审核 \u00501",
        "评审\u4fa7",
        "红队\u590d审",
        "审计 \u0042atch",
        "结构优化 \u0053lice 1",
        "任务书\u5207片 2",
        "追加\u6279",
        "收口\u6279",
        "\u7528户口径",
        "\u7528户原话",
        "依\u7528户指令",
        "会话\u4ea4接",
        "本批\u4ea4接",
        "\u4ea4接稿",
        "私有 \u0073kill",
        "独立\u5b9e验入口",
        "\u5b9e验包",
        "\u5be6驗包",
        "bidirectional \u006cab view",
        "pinned \u0074au experiment",
        "引擎译名核对\u002emd",
        "游戏译名核对\u002emd",
        ".zcode/\u0063ommands/wf/pack.md",
        "研究仓 \u0064ocs/sample.md",
        "审核结论\u002dsample.md",
    ):
        with tempfile.TemporaryDirectory() as folder:
            fixture = Path(folder) / "sample.py"
            fixture.write_text("# " + text, encoding="utf-8")
            check("开发口吻扫描拦截：" + text, bool(_PR.scan_sensitive(Path(folder))))
    check(
        "运行模块拒绝私有脚本路径",
        bool(_PR.public_text_problems("core/registry.py", ".zcode/skills/sample.py")),
    )
    for text in (
        "2026-10-25 维护者定：内部约定",
        "\u7528\u6237可以上传字体并选择正文",
        "该\u7528\u6237要先打开推送开关",
        "2026-10-25\n\u7528\u6237：玩家可见对话",
        "Astra、Gemini 外观与 Sol 节点",
        "游戏 Codex 图鉴和 codex/enemy.ts",
        "固定切片、列表 slice(0, 2) 与 LLM Guard 技术说明",
        "请审阅生成结果",
        ".zcode/skills/.zcodeignore",
        "偏好设置允许自选 GPT 模型",
    ):
        with tempfile.TemporaryDirectory() as folder:
            fixture = Path(folder) / "sample.py"
            fixture.write_text("# " + text, encoding="utf-8")
            check("开发口吻扫描保留：" + text, not _PR.scan_sensitive(Path(folder)))
    with tempfile.TemporaryDirectory() as folder:
        stage = Path(folder)
        for relative in (
            "tests/test_sync_guard.py",
            "pages/sdjk/index.html",
            "README.md",
            "LICENSE",
        ):
            fixture = stage / relative
            fixture.parent.mkdir(parents=True, exist_ok=True)
            fixture.write_text("\u0047PT\t评估", encoding="utf-8")
        hits = _PR.scan_sensitive(stage)
        check("各分发文本均扫描，守卫测试文件也在范围内", len(hits) == 4, str(hits))

# Official media references do not exempt a private host alias elsewhere in the same file.
if _PR is not None:
    for relative in (
        "core/messaging.py",
        "core/qq_media.py",
        "tests/test_messaging.py",
        "tests/test_qq_media.py",
    ):
        with tempfile.TemporaryDirectory() as folder:
            fixture = Path(folder) / relative
            fixture.parent.mkdir(parents=True, exist_ok=True)
            fixture.write_text("ref = 'qq" + "bot-media://image/v1/safe'", encoding="utf-8")
            check(
                "official media protocol allowed: " + relative, not _PR.scan_sensitive(Path(folder))
            )
            with fixture.open("a", encoding="utf-8") as out:
                out.write("\nhost = 'qq" + "bot'")
            check(
                "private host still rejected: " + relative, bool(_PR.scan_sensitive(Path(folder)))
            )
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / "sample.py").write_text(
            "ref = 'qq" + "bot-media://image/v1/safe'", encoding="utf-8"
        )
        check("media exemption is file-scoped", bool(_PR.scan_sensitive(Path(folder))))

if FAILED:
    print(f"✗ {len(FAILED)} 项失败：" + "、".join(FAILED))
    sys.exit(1)
print("✓ 开源同步与归档闸门全部通过")
