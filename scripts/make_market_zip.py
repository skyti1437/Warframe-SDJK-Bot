# -*- coding: utf-8 -*-
"""预检 GitHub / 市场自动导入归档，或生成兜底 flat ZIP。

★ **2026-10-04 起用途变更**：市场已与仓库绑定，**公开仓版号一变即自动推送** ——
本脚本产出的 zip **不再是发版的必经上传件**，保留用途改为：
使用 --github-archive 按 GitHub 的 git archive 路径预检自动导入包。
默认位置参数用法继续生成 flat ZIP，供市场绑定故障时兜底上传。

为什么要单独一个脚本：市场与「本地安装」要的 zip 结构**不一样**。

* `dist/package_release.py` 产出的 `astrbot_plugin_warframe_sdjkbot.zip` 是
  **嵌套一层** `astrbot_plugin_warframe_sdjkbot/...` —— 适合 AstrBot 从 zip 安装插件。
* 市场（cloud.astrbot.app 上传压缩包通道）要的是 **flat**：`main.py` / `README.md`
  直接在最外层。2026-09-19 下载线上 v1.0.2 产物核实：159 条目、2.41MB、
  顶层元素就是 `.gitattributes / .github / README.md / _conf_schema.json …`，
  **没有** 插件名目录。该历史上传通道与当前仓库自动导入的归档结构不同。
* 仓库自动导入使用带 repo-commit/ 前缀的 GitHub ZIP，遵循 .gitattributes
  的 export-ignore。预检从完整开源 stage 建隔离 Git 提交，按独立运行文件清单
  对拍归档路径与内容。公开仓仍同步完整 stage，CI 与 README 图片保留在 Git 树中。

用法（先跑 `python dist/package_release.py --opensource` 准备好开源目录）：

    python scripts/make_market_zip.py [输出路径]
    python scripts/make_market_zip.py --github-archive [输出路径]

对应默认后缀为 -market.zip / -github.zip。正式发版使用 --github-archive，按 PyPI 元数据校验 OCR wheel。
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import os
import sys
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path, PureWindowsPath

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.check_public_material import check_file  # noqa: E402
from scripts.lock_ocr_wheels import MANIFEST_PATH, verify_release_wheels  # noqa: E402

OSS_DIR = ROOT / "dist" / "opensource" / "astrbot_plugin_warframe_sdjkbot"
# GitHub 归档用十进制 16 MB 上限，平铺包沿用 16 MiB 上限。
MAX_MARKET_BYTES = 16_000_000
MAX_FLAT_BYTES = 16 * 1024 * 1024

# 排除清单优先复用打包脚本的（避免两处走散）；但 `dist/` 不进分发包，
# 所以别人拿到的是开源包时这个 import 会失败 —— 那时退回下面这份等价清单。
try:
    sys.path.insert(0, str(ROOT / "dist"))
    import package_release as pr  # noqa: E402

    SKIP_DIRS = set(pr.EXCLUDE_DIRS) | set(pr.OSS_EXCLUDE_DIRS)
    SKIP_FILES = set(pr.EXCLUDE_FILES) | set(pr.OSS_EXCLUDE_FILES)
    SKIP_SUFFIX = set(pr.EXCLUDE_SUFFIX)
    SKIP_GLOBS = tuple(pr.EXCLUDE_GLOBS)
    SKIP_SOURCE = "dist/package_release.py"
except Exception:  # noqa: BLE001
    # 公开包缺少主打包脚本时使用内置排除清单。
    SKIP_DIRS = {
        ".git",
        "__pycache__",
        ".pytest_cache",
        "runtime",
        ".venv",
        "venv",
        "node_modules",
        ".idea",
        ".vscode",
        "dist",
        ".audit",
        "kb_src",
        "_cache",
        "docs",
        "outputs",
        "output",
        ".zcode",
        ".archive",
    }
    # 注：fonts/ 不再整体排除（2026-09-25）——随包放行子集字体
    # NotoSansCJKsc-Subset-{Regular,Bold}.otf（约 6.6MB，市场版开箱出图）；
    # 完整 ttc 由 SKIP_FILES 兜底排除。
    SKIP_FILES = {
        "deploy.sh",
        ".DS_Store",
        ".gitattributes",
        ".gitignore",
        "SDJKwfbot_README.md",
        "wm_ranks.json",
        "riven_weekly.json",
        "wiki_disp.json",
        "package_reverse_searcher_sdjk.py",
        "NotoSansCJK-Regular.ttc",
        "NotoSansCJK-Bold.ttc",
    }
    SKIP_SUFFIX = {".pyc", ".pyo"}
    SKIP_GLOBS = (
        "*报告*.md",
        "*调研*.md",
        "*诊断*.md",
        "*对照*.md",
        "*核验*.md",
        "*体检*.md",
        "*复评*.md",
        "*选型*.md",
        "*实测*.md",
        "*结案*.md",
        "*澄清*.md",
        "*方案*.md",
        "*.diff",
        "*.patch",
        "*_before_*.json",
    )
    SKIP_SOURCE = "内置回退清单"
    pr = None  # 独立运行（无 dist/）时用下方镜像判据


# ---------------------------------------------------------------------------
# 随包种子校验，与 dist/package_release.py 使用相同判据
# ---------------------------------------------------------------------------
# 投影与独立市场打包共用 core.data_registry 的骨架校验。
# 效价动态字段残留 / 静态骨架损坏 / 言录使动态货单残留均拒绝，不提供 bypass。
def _seed_problems(files: dict[str, bytes]) -> list[str]:
    """校验已读取的投影字节，与归档共享同一份快照。"""
    from core.asset_packs import MANIFEST, parse_manifest
    from core.data_registry import (
        acrithis_seed_problems,
        natahgasa_seed_problems,
        valence_seed_problems,
    )

    problems = []
    for name, check in (
        ("core/data/rotations.json", valence_seed_problems),
        ("core/data/de/acrichis_week.json", acrithis_seed_problems),
        ("core/data/de/natahgasa_week.json", natahgasa_seed_problems),
    ):
        try:
            problems.extend(check(json.loads(files[name])))
        except (KeyError, OSError, ValueError) as exc:
            problems.append(f"{name} 不可读/损坏：{exc}")
    try:
        parse_manifest(files[f"core/data/{MANIFEST}"])
    except (KeyError, ValueError) as exc:
        problems.append(f"{MANIFEST} 不可读/损坏：{exc}")
    return problems


# ---------------------------------------------------------------------------
# 市场件专属排除（2026-09-22 瘦身：条目 177 → 80）
# ---------------------------------------------------------------------------
# 开源**仓库**保留 tests / scripts / .github 等开发与验证物料（透明、可复现）；
# 但市场安装用户只需要运行时必需件——这些物料进安装包是死代码，白占体积还
# 扩大审读面。目标形态：core / main.py / metadata.yaml / _conf_schema.json /
# requirements.txt / README.md / CHANGELOG.md / LICENSE / kb/。
# （.gitignore / .gitattributes 已被上方 SKIP_FILES 排除，不重复列。）
# assets：README 参考图，插件运行用不到
MARKET_SKIP_DIRS = {"tests", "scripts", ".github", "assets"}
MARKET_SKIP_FILES = {
    "README.en.md",  # 英文文档由中文安装包 README 链接到公开仓
    "CHANGELOG.en.md",  # 英文更新日志随公开仓分发，市场包保留中文 CHANGELOG.md
    ".gitleaks.toml",  # 仓库门面（防泄漏 CI 配置），非运行件
    # ruff 配置（2026-09-25）：开发物料，市场安装用户不需要
    "pyproject.toml",
    # 根目录的三个数据构建入口（scripts/ 里的同族已随目录整体排除）
    "build_damage_data.py",
    "build_de_data.py",
    "build_stances.py",
}
# 条目基线：177（v1.0.5 前）→ 80（v1.0.5 瘦身）→ 82（v1.0.6：+core/matching.py、
# +core/data/dispositions_rivenmirror.json，变体解析倾向数据随市场件分发）。
# 与 package_release.EXPECTED_OSS_STAGE_FILES 同理——有意变更须同步
# 此常量并在 commit 正文列文件名与理由。
# → 98（金星小帐篷：+core/data/de/venus_job_manifest.json —— 随包的点位清单，
#   否则市场版小帐篷无数据源；构建脚本在 scripts/ 不进市场件）。
# → 97（删「对话助手」指令：-core/data/kim.json；实测改前 98 → 改后 97）。
# → 98（2026-09-27 §五：+core/data/de/zh_ext.json —— 市场版也要能查到官方简中，
#   否则卡面照样落英文；构建脚本 scripts/build_zh_ext.py 不进市场件）
# → 111（2026-09-29 结构优化 D1-D11：+core/commands/ 13 个 .py（__init__/
#   base/daily/progress/arbitration/rotations/relic/market/riven/wiki_misc/
#   vision/scan/dun）—— main.py 拆解为 Mixin 子包，运行期 import 必随包。
#   ⚠ D1-D11 各笔只同步了 stage 常量漏本常量（优化批不打市场件未暴露），
#   由合并链 make_market_zip 预检抓出，本笔补正：98 + 13 = 111。）
# → 108（2026-10-02 紫卡家族判定改用 DE 官方 parentName 谱系：
#   +core/data/de/riven_families.json —— 家族判定运行期必读，市场版同样需要）
# ⚠ 2026-10-03 复核：批 E 曾把本常量抬到 109，理由写「+scripts/build_riven_families.py」
#   —— **该理由不成立**（scripts/ 不进市场件；用 5717837 干净 worktree 重建实测=108），
#   属「幻觉性抬基线」。真实演进：批 E 实测 108（常量当时误为 109，两值不符未被发现）
#   → 本笔 +core/data/de/palladino_shop.json（碎银兑换表，运行期必读）⇒ 实测 109，
#   与既有常量恰好相符；本笔只补注释不改数，**别再照着 109 那个中间值反推历史**。
# → 110（2026-10-03 B1 翻译批：+core/data/de/name_bilingual.json 双语名称表，运行期必读）
# → 111（2026-10-04 警报奖励批：+core/data/de/storeitems_zh.json，scripts/ 不进市场件）
# → 112（2026-10-09 插件 Logo：+logo.png —— 顶层文件，随市场卡片展示）
# → 113（2026-10-09 wfsim 对照 B 批：+core/data/co_behavior.json —— CO 桶别表，运行期必读）
# 2026-10-16 插件页面批 +3：core/webpanel.py、pages/sdjk/index.html、.astrbot-plugin/i18n/zh-CN.json
# 2026-10-17 数据登记表批 +1：core/data_registry.py（随包数据登记表与统一健康判据，
# 面板 / health / 打包闸门读同一份；tests/ 不进市场件）
# 2026-10-17 清理批 −2：core/data/de/fissureModifiers.json、core/data/de/syndicatesData.json（插件零读取）
# 2026-11-20 完整模拟接入 159 → 161（core/portable_install.py、core/portable_riven.py）。
# 2026-11-20 同工况离线紫卡对照 161 → 162（core/data/riven_reroll_comparisons.json）。
# 2026-11-21 完整模拟双语显示表使市场运行文件 162 → 163。
# 2026-11-21 随包配装复算数据使市场运行文件 163 → 164。
# Phase 0A 169 → 171：资产包管理器与发布清单。
# Phase 0B-1 Wiki 中英文、旧 Bold 和遗物反查移出运行包。
# 紫卡官繁武器名与分析显示词表新增 2 个运行文件。
# 移除三个标准靶档位的离线配装及词条表和旧紫卡对照，市场运行文件 175 → 168。
# 运维视图统一使用 views/00-sdjk，市场运行文件数不变。
# 共用周商店的缓存和运行目录校验。
EXPECTED_MARKET_ENTRIES = 448
# 固定时间戳以便逐字节重建归档，可通过 SOURCE_DATE_EPOCH 覆盖。
ZIP_EPOCH_DEFAULT = 1767225600  # 2026-01-01T00:00:00Z


def _zip_datetime() -> tuple:
    """统一 ZIP 成员时间戳，超出格式范围时取最近的可表示时刻。"""
    raw = os.environ.get("SOURCE_DATE_EPOCH", "")
    try:
        epoch = int(raw) if raw.strip() else ZIP_EPOCH_DEFAULT
    except ValueError:
        epoch = ZIP_EPOCH_DEFAULT
    t = time.gmtime(min(max(epoch, 315532800), 4354819198))  # 1980-01-01 至 2107-12-31
    return (t.tm_year, t.tm_mon, t.tm_mday, t.tm_hour, t.tm_min, t.tm_sec)


# 开源 stage 的期望文件数（★ 必须与 dist/package_release.py::EXPECTED_OSS_STAGE_FILES **同步**；
# 两处基线任一变动都要同笔改）。
# 文件数用于初筛，GitHub 归档模式还要逐字节核对候选提交的开源投影。
# 中英文指令卡片、面板截图与资源示例随源码分发，市场 ZIP 仍按运行文件计数。
EXPECTED_STAGE_FILES = 711
EXPECTED_VOID_STAGE_FILES = 761
EXPECTED_VOID_ENTRIES = 513

MODERN_ADAPTERS = (
    "expedition_bridge.py",
    "expedition_card.py",
    "expedition_panel.py",
    "loadout_studio.py",
    "panel_theme.py",
    "player_views.py",
    "query_board.py",
    "query_document.py",
)


def projection_limits(files: dict[str, bytes]) -> tuple[int, int]:
    """固定提交决定使用哪套清单，调用目录和本机配置不参与。"""
    profile = json.loads(files.get("profile.json", b"{}"))
    shell = profile.get("shell")
    if shell == "ui_modern":
        return EXPECTED_VOID_STAGE_FILES, EXPECTED_VOID_ENTRIES
    if shell == "ui_orokin" or "profile.json" not in files:
        return EXPECTED_STAGE_FILES, EXPECTED_MARKET_ENTRIES
    raise ValueError("未知的插件界面")


def market_files(
    files: dict[str, bytes], *, view_modules: tuple[str, ...] | None = None
) -> dict[str, bytes]:
    """运行文件清单，与 Git 属性规则独立对拍，防止误排或漏排。"""
    out = {}
    ignore = SKIP_DIRS | MARKET_SKIP_DIRS
    if "profile.json" in files:
        profile = json.loads(files["profile.json"])
        shell = profile.get("shell")
        if not re.fullmatch(r"ui_[a-z0-9_]+", shell or ""):
            raise ValueError("Invalid presentation profile")
        if view_modules is None:
            view_modules = MODERN_ADAPTERS if shell == "ui_modern" else ()
        if not all(re.fullmatch(r"[a-z][a-z0-9_]*\.py", f) for f in view_modules):
            raise ValueError("Invalid view module name")
        allowed = {
            shell + "/" + f for f in ("__init__.py", "bundle.py", "render.py", *view_modules)
        }
        adapters = {k for k in files if k.startswith("ui_") and "/" in k}
        if adapters != allowed:
            raise ValueError("Incomplete or mixed view bundle")
        ignore = ignore - {shell}
    for name, content in files.items():
        rel = Path(name)
        if any(
            part in {"", ".", ".."}
            or part.startswith("._")
            or part.endswith((" ", "."))
            or not part.isprintable()
            or any(c in part for c in "\\:")
            or PureWindowsPath(part).is_reserved()
            for part in name.split("/")
        ):
            raise ValueError(f"非法归档路径：{name}")
        if set(rel.parts) & ignore:
            continue
        if rel.name in SKIP_FILES | MARKET_SKIP_FILES or rel.suffix in SKIP_SUFFIX:
            continue
        if any(rel.match(g) for g in SKIP_GLOBS):
            continue
        if rel.suffix.lower() in {".whl", ".onnx"}:
            raise ValueError(f"市场包包含应由本地 OCR 安装器下载的文件：{name}")
        out[name] = content
    required = {
        "main.py",
        "metadata.yaml",
        "_conf_schema.json",
        "requirements.txt",
        "README.md",
        "CHANGELOG.md",
        "core/__init__.py",
        "pages/sdjk/index.html",
        "views/fissure-watch/index.html",
        "views/loadout-compare/index.html",
    }
    # 历史开源投影仍使用原视图名，按各自声明验证入口。
    metadata = out.get("metadata.yaml", b"")
    if re.search(rb"(?m)^[ \t]*-[ \t]+name:[ \t]+00-sdjk[ \t]*\r?$", metadata):
        required.add("views/00-sdjk/index.html")
    else:
        required.add("views/sdjk/index.html")
    missing = sorted(required - out.keys())
    if missing:
        raise ValueError("市场包缺少必选入口：" + "、".join(missing))
    return out


def make_flat_archive(expected: dict[str, bytes], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".market-", dir=out.parent) as tmp:
        archive = Path(tmp) / "market.zip"
        dt = _zip_datetime()
        with zipfile.ZipFile(archive, "w") as z:
            for name, data in sorted(expected.items()):
                zi = zipfile.ZipInfo(name, date_time=dt)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = 0o100644 << 16
                z.writestr(zi, data)
        with zipfile.ZipFile(archive) as z:
            entries = z.infolist()
            if (
                len(entries) != len(expected)
                or {i.filename: z.read(i) for i in entries} != expected
            ):
                raise ValueError("平铺 ZIP 路径、内容或数量与运行文件清单不一致")
        if archive.stat().st_size > MAX_FLAT_BYTES:
            raise ValueError(f"平铺包超过 {MAX_FLAT_BYTES} 字节上限")
        check_file(out.name, archive.read_bytes())
        archive.replace(out)


def _git_environment() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ATTR_NOSYSTEM="1")
    return env


def _git(repo: Path, *args: str, env=None, stdin=None) -> bytes:
    return subprocess.run(
        ["git", "-c", f"core.attributesFile={os.devnull}", *args],
        cwd=repo,
        env=env if env is not None else _git_environment(),
        input=stdin,
        check=True,
        capture_output=True,
    ).stdout


def _public_tree(root: Path) -> tuple[str, dict[str, bytes]]:
    if any(
        (root / "dist" / name).exists() for name in ("package_release.py", "sync_opensource.py")
    ):
        raise ValueError("私有构建树须使用原有同步闸门")
    top = Path(os.fsdecode(_git(root, "rev-parse", "--show-toplevel").rstrip(b"\n")))
    if top.resolve() != root.resolve():
        raise ValueError("公开 checkout 的 Git 顶层必须与脚本仓库一致")
    commit = _git(root, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    tree = {}
    for entry in _git(root, "ls-tree", "-r", "-z", commit).split(b"\0"):
        if entry:
            meta, name = entry.split(b"\t", 1)
            mode, kind, digest = meta.split()
            if kind != b"blob" or mode not in (b"100644", b"100755"):
                raise ValueError("公开投影包含非常规 Git 文件")
            tree[name.decode("utf-8")] = digest
    if any(name.startswith("dist/") for name in tree) or ".gitattributes" not in tree:
        raise ValueError("提交不是公开投影")
    if len(tree) not in {EXPECTED_STAGE_FILES, EXPECTED_VOID_STAGE_FILES}:
        raise ValueError(f"公开提交文件数 {len(tree)} 不符合基线")
    response = io.BytesIO(
        _git(root, "cat-file", "--batch", stdin=b"\n".join(tree.values()) + b"\n")
    )
    files = {}
    for name, digest in tree.items():
        actual, kind, size = response.readline().split()
        if actual != digest or kind != b"blob":
            raise ValueError("Git blob 与公开提交不一致")
        length = int(size)
        files[name] = response.read(length)
        if len(files[name]) != length or response.read(1) != b"\n":
            raise ValueError("Git blob 读取不完整")
    expected, _ = projection_limits(files)
    if len(tree) != expected:
        raise ValueError(f"公开提交文件数 {len(tree)} != 基线 {expected}")
    return commit, files


def _publish_github(
    repo,
    commit,
    files,
    out,
    *,
    candidate=None,
    budget=None,
    enforce=False,
    top=20,
    view_modules=None,
):
    expected = market_files(files, view_modules=view_modules)
    project = "Warframe-SDJK-Bot"
    if "profile.json" in files:
        project = json.loads(files["profile.json"])["repository"].rsplit("/", 1)[-1]
        if not re.fullmatch(r"Warframe-SDJK-[A-Za-z0-9-]+", project):
            raise ValueError("Invalid repository name")
    prefix = f"{project}-{commit}/"
    out = out.parent.resolve() / out.name
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".market-", dir=out.parent) as tmp:
        archive = Path(tmp) / "archive.zip"
        # Git 会按主机本地时区写入 ZIP 目录时间。只固定归档子进程以便跨时区复验。
        _git(
            repo,
            "archive",
            "--format=zip",
            f"--prefix={prefix}",
            f"--output={archive}",
            commit,
            env={**_git_environment(), "TZ": "UTC0"},
        )
        with zipfile.ZipFile(archive) as z:
            entries = [i for i in z.infolist() if not i.is_dir()]
            actual = {
                i.filename.removeprefix(prefix): z.read(i)
                for i in entries
                if i.filename.startswith(prefix)
            }
        if len(entries) != len(actual) or actual != expected:
            missing = sorted(expected.keys() - actual.keys())
            extra = sorted(actual.keys() - expected.keys())
            changed = sorted(k for k in actual.keys() & expected.keys() if actual[k] != expected[k])
            raise ValueError(
                f"Git 归档与运行文件清单不一致：缺失={missing}，多出={extra}，内容变化={changed}"
            )
        size = archive.stat().st_size
        check_file(out.name, archive.read_bytes())
        ledger = sorted(
            (i.filename.removeprefix(prefix), i.file_size, i.compress_size) for i in entries
        )
        ledger.sort(key=lambda row: -row[2])
        print(
            f"候选 SHA {candidate or commit} | stage {len(files)} | 市场 {len(entries)} | ZIP {size} B"
        )
        print("路径\t原始字节\t压缩字节")
        for name, raw, compressed in ledger if top == 0 else ledger[:top]:
            print(f"{name}\t{raw}\t{compressed}")
        if budget is not None:
            delta = size - budget
            print(f"工程预算 {budget} B | ZIP - 预算 {delta:+d} B")
            if delta > 0:
                print(f"⚠ 工程预算超出 {delta} B")
        if size > MAX_MARKET_BYTES:
            raise ValueError(f"Git 归档超过 {MAX_MARKET_BYTES} 字节上限")
        if enforce and size > budget:
            raise ValueError("Git 归档超过严格工程预算")
        archive.replace(out)


def make_github_archive(files: dict[str, bytes], out: Path, **options) -> None:
    """由完整开源投影构建 Git 归档，对拍通过后原子写出，不访问远端。"""
    market_files(files, view_modules=options.get("view_modules"))
    out = out.parent.resolve() / out.name
    out.parent.mkdir(parents=True, exist_ok=True)
    env = _git_environment()
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_AUTHOR_NAME="archive-preview",
        GIT_AUTHOR_EMAIL="archive@example.invalid",
        GIT_COMMITTER_NAME="archive-preview",
        GIT_COMMITTER_EMAIL="archive@example.invalid",
        GIT_AUTHOR_DATE="2026-01-01T00:00:00Z",
        GIT_COMMITTER_DATE="2026-01-01T00:00:00Z",
    )
    with tempfile.TemporaryDirectory(prefix=".archive-", dir=out.parent) as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()

        def git(*args: str) -> bytes:
            return _git(repo, *args, env=env)

        git("init", "--quiet", "--template=", "--object-format=sha1", "-b", "archive-preview")
        for name, content in files.items():
            rel = Path(name)
            if rel.is_absolute() or ".." in rel.parts or ".git" in rel.parts:
                raise ValueError(f"非法归档路径：{name}")
            target = repo / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            target.chmod(0o644)
        git("add", "--force", "--all")
        staged = {}
        for entry in git("ls-files", "--stage", "-z").split(b"\0"):
            if entry:
                meta, name = entry.split(b"\t", 1)
                staged[name.decode()] = meta.split()[1].decode()
        original = {
            name: hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
            for name, data in files.items()
        }
        if staged != original:
            raise ValueError("临时 Git 提交与开源投影字节不一致（检查换行或过滤器）")
        # 临时仓只创建一条提交。避免后台维护在退出清理时又写入 .git/info。
        git(
            "-c", "maintenance.auto=false", "-c", "gc.auto=0", "commit", "--quiet", "-m", "归档预检"
        )
        commit = git("rev-parse", "HEAD").decode().strip()
        _publish_github(repo, commit, files, out, **options)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path)
    parser.add_argument("--out", type=Path, help="指定归档路径")
    parser.add_argument("--github-archive", action="store_true", help="预检市场自动导入归档")
    parser.add_argument(
        "--public-checkout", action="store_true", help="从公开 checkout 的固定提交归档"
    )
    parser.add_argument("--budget-bytes", type=int, help="工程预算，默认只告警")
    parser.add_argument("--enforce-budget", action="store_true", help="工程预算超限时失败")
    parser.add_argument("--top", type=int, default=20, help="账本行数，0 输出全表")
    args = parser.parse_args()
    if args.output is not None and args.out is not None:
        parser.error("输出路径只能指定一次")
    args.output = args.out or args.output
    if not args.github_archive and (
        args.public_checkout
        or args.budget_bytes is not None
        or args.enforce_budget
        or args.top != 20
    ):
        parser.error("市场预算与公开 checkout 选项需要 --github-archive")
    if args.public_checkout and args.output is None:
        parser.error("公开 checkout 必须指定仓库外的归档路径")
    if args.budget_bytes is not None and args.budget_bytes < 1:
        parser.error("--budget-bytes 必须是正整数")
    if args.enforce_budget and args.budget_bytes is None:
        parser.error("--enforce-budget 需要 --budget-bytes")
    if args.top < 0:
        parser.error("--top 不能为负数")
    if not args.public_checkout and not OSS_DIR.is_dir():
        print(f"✗ 找不到开源目录 {OSS_DIR}\n  先跑：python dist/package_release.py --opensource")
        return 2

    try:
        if args.public_checkout:
            commit, files = _public_tree(ROOT)
            info_attrs = Path(
                os.fsdecode(_git(ROOT, "rev-parse", "--git-path", "info/attributes").rstrip(b"\n"))
            )
            if (ROOT / info_attrs).is_file() and (ROOT / info_attrs).stat().st_size:
                raise ValueError("公开 checkout 存在 Git 本地归档属性覆盖")
        elif args.github_archive:
            if pr is None:
                print("✗ GitHub 归档预检需要私有构建树的 dist/ 同步闸门")
                return 2
            from sync_opensource import candidate_sha, local_gates, stage_files

            commit = candidate_sha(ROOT)
            files = stage_files(OSS_DIR)
            ok, evidence = local_gates(files, ROOT, commit)
            print("\n".join(evidence))
            if not ok:
                return 1
        else:
            from sync_opensource import stage_files

            files = stage_files(OSS_DIR, skip_bytecode=True)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"✗ 读取开源投影失败：{exc}")
        return 1

    # 静态结构损坏或有动态字段残留时拒绝打包。
    problems = _seed_problems(files)
    if problems:
        print("✗ [种子新鲜度闸门] 拒绝打包 ——")
        for p in problems:
            print("  - " + p)
        print(
            "  效价种子只保留轮换骨架；言录使只保留静态候选目录，修复 "
            "core/data/de/acrichis_week.json 后重跑（见 dist/package_release.py::_SEED_FIX_GUIDE）"
        )
        return 1

    stage_count = len(files)
    try:
        stage_expected, runtime_expected = projection_limits(files)
    except (AttributeError, ValueError) as exc:
        print(f"✗ 版本声明不合法，{exc}")
        return 1
    if stage_count != stage_expected:
        print(
            f"✗ [stage 新鲜度闸门] stage 文件数 {stage_count} != 基线 {stage_expected}"
            " —— stage 未追平 HEAD，先重跑：python dist/package_release.py --opensource"
        )
        return 1

    try:
        expected = market_files(files)
        if pr is not None and not args.github_archive:
            for name, data in expected.items():
                if problems := pr.public_file_problems(name, data):
                    raise ValueError("、".join(problems))
        if len(expected) != runtime_expected:
            raise ValueError(f"运行文件数 {len(expected)} != 基线 {runtime_expected}")
        meta = files["metadata.yaml"].decode("utf-8")
        version = re.search(r"^version:\s*v?([\d.]+)\s*$", meta, re.M)
        if not version:
            raise ValueError("metadata.yaml 缺少版本")
        suffix = "github" if args.github_archive else "market"
        out = (
            args.output
            or ROOT / "dist" / f"astrbot_plugin_warframe_sdjkbot-{version[1]}-{suffix}.zip"
        )
        if out.is_symlink():
            raise ValueError("归档输出不允许使用符号链接")
        out = out.parent.resolve() / out.name
        bound = ROOT if args.public_checkout else OSS_DIR
        if out.is_relative_to(bound.resolve()):
            raise ValueError("归档输出须位于公开 checkout / 开源 stage 之外")
        if args.github_archive:
            checked = verify_release_wheels(expected[MANIFEST_PATH])
            print(f"✓ PyPI 对拍：{checked} 条 OCR wheel 记录一致")
        options = dict(budget=args.budget_bytes, enforce=args.enforce_budget, top=args.top)
        if args.public_checkout:
            _publish_github(ROOT, commit, files, out, **options)
        elif args.github_archive:
            make_github_archive(files, out, candidate=commit, **options)
        else:
            make_flat_archive(expected, out)
    except (
        OSError,
        KeyError,
        ValueError,
        RuntimeError,
        zipfile.BadZipFile,
        subprocess.CalledProcessError,
    ) as exc:
        print(f"✗ 市场打包失败：{exc}")
        return 1
    print(f"[{suffix}] {out}（{len(expected)} 文件，{out.stat().st_size} 字节）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
