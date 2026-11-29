# -*- coding: utf-8 -*-
"""市场规范合规守卫（python3 tests/test_market_compliance.py）

AstrBot 插件市场（cloud.astrbot.app）的自动安全检查（LLM Guard）曾以此理由
把 v1.0.0 / v1.0.1 判为 **Rejected**：

1. **日志**：日志器必须从 ``astrbot.api.logger`` 获取，禁止自行
   ``logging.getLogger(...)``（当时 core/api_client.py 与 core/render.py 违规）；
2. **数据位置**：用户数据与运行期快照必须写 ``data/plugin_data/<插件名>``，
   不得落在插件包目录（插件包对安装用户只读，升级还会整包覆盖，写进去必然丢）。

这里把两条钉死，并顺带守住插件身份三处一致，免得下次改一处忘一处又被打回。
"""

from __future__ import annotations

import ast
import asyncio
import os
import re
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FAILED: list[str] = []


def check(name: str, cond: bool, detail: str = ""):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  -> {detail}" if detail and not cond else ""))
    if not cond:
        FAILED.append(name)


# ---------------------------------------------------------------------------
# 1. 日志：一律走 astrbot.api.logger（禁止自行 logging.getLogger）
# ---------------------------------------------------------------------------
runtime_sources = (
    [ROOT / "main.py"]
    + sorted((ROOT / "core").glob("*.py"))
    + sorted((ROOT / "core" / "commands").glob("*.py"))
)
offenders = []
for p in runtime_sources:
    if not p.is_file():
        continue
    for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if "logging.getLogger(" in line or re.match(r"^import logging\b", stripped):
            offenders.append(f"{p.relative_to(ROOT)}:{i}")
check("运行期代码无 logging.getLogger / import logging", not offenders, "、".join(offenders))

lc = ROOT / "core" / "logging_compat.py"
check(
    "日志出口收敛在 core/logging_compat.py",
    lc.is_file() and "from astrbot.api import logger" in lc.read_text(encoding="utf-8"),
)
check(
    "main.py 的日志同样来自 astrbot.api.logger",
    "from astrbot.api import AstrBotConfig, logger"
    in (ROOT / "main.py").read_text(encoding="utf-8"),
)

# ---------------------------------------------------------------------------
# 2. 数据位置：写盘一律落到运行期目录（data/plugin_data/<插件名>）
# ---------------------------------------------------------------------------
main_src = (ROOT / "main.py").read_text(encoding="utf-8")
api_src = (ROOT / "core" / "api_client.py").read_text(encoding="utf-8")

check(
    "main.py 用 AstrBot 官方数据目录 API（StarTools.get_data_dir）",
    "StarTools.get_data_dir(" in main_src and "_resolve_data_dir" in main_src,
)
check(
    "用户数据（组设置/订阅/卡片缓存）挂在运行期数据目录下",
    # 版式无关（2026-10-04 ruff format 后改）：构造调用可能被折行，用正则容忍 \s*
    bool(re.search(r'GroupStore\(\s*data_dir / "groups\.json"', main_src))
    and bool(re.search(r'SubscriptionStore\(\s*data_dir / "subscriptions\.json"', main_src))
    and bool(re.search(r'ImageRenderer\(\s*data_dir / "cards"', main_src)),
)
check(
    "不再往插件目录 runtime/ 写数据",
    'runtime = PLUGIN_DIR / "runtime"' not in main_src,
    "main.py 仍出现 runtime = PLUGIN_DIR / 'runtime'",
)

# 运行期快照（排行落盘 / 紫卡周报 / 倾向表 / 轮换）必须经 core.paths
stale = [
    pat
    for pat in (
        'DATA_DIR / "wm_ranks.json"',
        'DATA_DIR / "riven_weekly.json"',
        'DATA_DIR / "de" / "wiki_disp.json"',
        'DATA_DIR / "rotations.json"',
    )
    if pat in api_src
]
check("core/api_client.py 的运行期快照不再指向包内 core/data", not stale, "、".join(stale))
check(
    "core/api_client.py 写盘统一经 core.paths.write_path",
    api_src.count("paths.write_path(") >= 4 and "paths.read_path(" in api_src,
)

# 行为验证：注入运行目录后，写路径必须落在注入目录内
import core.paths as P  # noqa: E402

tmp = Path(tempfile.mkdtemp())
P.set_run_dir(tmp)
w = P.write_path("de/wiki_disp.json")
check("write_path 落在注入的运行期目录内", str(w).startswith(str(tmp)), str(w))
r = P.read_path("rotations.json")  # 运行目录没有 → 回退包内种子
check("read_path 缺文件时回退包内种子", r.exists() and str(r).startswith(str(P.PKG_DATA)), str(r))
P.set_run_dir(None)

from core import asset_packs as A  # noqa: E402
from test_asset_packs import PACK, Fixture, chunks, pack  # noqa: E402

asset_src = (ROOT / "core" / "asset_packs.py").read_text(encoding="utf-8")
forbidden = {"subprocess", "eval", "exec", "system", "Popen", "pip_installer"}
tree = ast.parse(asset_src)
names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
names |= {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
names |= {
    alias.name.split(".")[0]
    for node in ast.walk(tree)
    if isinstance(node, (ast.Import, ast.ImportFrom))
    for alias in node.names
}
check("资产管理器没有执行或依赖安装通道", not names & forbidden, str(names & forbidden))


async def _asset_boundaries():
    with tempfile.TemporaryDirectory() as temp:
        f = Fixture(Path(temp))
        one, two = pack("1.0.0"), pack("2.0.0")
        f.add(one, two)
        sentinel = f.package / "sentinel.txt"
        sentinel.write_bytes(b"read-only source")
        before = {p: p.read_bytes() for p in f.package.rglob("*") if p.is_file()}
        net = await f.manager.install_pack(PACK, version="1.0.0")
        offline = await f.put(two[1])
        rolled = await f.manager.rollback_pack(PACK)
        check(
            "资产安装、上传和回退完成，源码无写入，持久化仅在 assets/",
            net.get("source") == "official"
            and offline["source"] == "local"
            and rolled["active_version"] == "1.0.0"
            and {p: p.read_bytes() for p in f.package.rglob("*") if p.is_file()} == before
            and {p.name for p in f.runtime.iterdir()} == {"assets"},
        )

        async def rejected(root, code):
            manager = A.AssetPackManager(root, package_data=f.package)
            try:
                await manager.import_local_archive(PACK, chunks(two[1]))
            except A.AssetPackError as exc:
                return exc.code == code
            return False

        check(
            "缺少官方根、根不存在及源码根时写入失败",
            await rejected(None, "storage_unavailable")
            and await rejected(f.root / "missing", "storage_unavailable")
            and await rejected(f.package, "storage_unavailable"),
        )
        run = f.root / "linked-assets"
        run.mkdir()
        (run / "assets").symlink_to(f.package, target_is_directory=True)
        (f.root / "linked-root").symlink_to(f.runtime, target_is_directory=True)
        check(
            "根或 assets 为符号链接时拒绝写入",
            await rejected(run, "unsafe_storage")
            and await rejected(f.root / "linked-root", "unsafe_storage"),
        )
        folder = f.folder
        for name in ("active.json", "2.0.0", "2.0.0/tables/first.json"):
            path = folder / name
            held = path.with_name(path.name + ".held")
            path.rename(held)
            path.symlink_to(sentinel)
            code = "version_conflict" if "/" in name else "unsafe_storage"
            check(f"拒绝托管路径符号链接 {name}", await rejected(f.runtime, code))
            path.unlink()
            held.rename(path)
        check("出界软链接未改动源码哨兵或发布清单", {p: p.read_bytes() for p in before} == before)


asyncio.run(_asset_boundaries())

sys.path.insert(0, str(ROOT / "scripts"))
import make_market_zip as market  # noqa: E402

with tempfile.TemporaryDirectory() as temp:
    checkout = Path(temp).resolve() / "checkout"
    checkout.mkdir()
    (checkout / "linked.zip").symlink_to(checkout / "inside.zip")
    files = {"metadata.yaml": b"version: v1.3.6\n"}
    args = ["make_market_zip.py", "--github-archive", "--public-checkout"]
    old_cwd = Path.cwd()
    try:
        os.chdir(checkout)
        with (
            patch.object(market, "ROOT", checkout),
            patch.object(market, "EXPECTED_STAGE_FILES", 1),
            patch.object(market, "EXPECTED_MARKET_ENTRIES", 1),
            patch.object(market, "_public_tree", return_value=("a" * 40, files)),
            patch.object(market, "_git", return_value=b".git/info/attributes\n"),
            patch.object(market, "_seed_problems", return_value=[]),
            patch.object(market, "market_files", return_value=files),
            patch.object(
                market, "_publish_github", side_effect=lambda *a, **k: a[3].write_bytes(b"zip")
            ) as publish,
        ):
            with patch.object(sys, "argv", [*args, "../market.zip"]):
                check(
                    "公开 checkout 接受解析后落在仓外的 ../market.zip",
                    market.main() == 0 and (checkout.parent / "market.zip").is_file(),
                )
            before = publish.call_count
            for output in ("linked.zip", "../checkout/inside.zip"):
                with patch.object(sys, "argv", [*args, output]):
                    check(f"公开 checkout 拒绝解析后落在仓内的 {output}", market.main() == 1)
            check("仓内目标从未调用归档发布", publish.call_count == before)
    finally:
        os.chdir(old_cwd)

# ---------------------------------------------------------------------------
# 3. 插件身份三处一致（metadata.yaml / PLUGIN_NAME / @register）
# ---------------------------------------------------------------------------
meta = (ROOT / "metadata.yaml").read_text(encoding="utf-8")
meta_name = ""
for line in meta.splitlines():
    if line.startswith("name:"):
        meta_name = line.split(":", 1)[1].strip()
        break
m_reg = re.search(r'@register\(\s*"([^"]+)"', main_src)
reg_name = m_reg.group(1) if m_reg else ""
m_const = re.search(r'^PLUGIN_NAME = "([^"]+)"', main_src, re.M)
const_name = m_const.group(1) if m_const else ""

check(
    "metadata.yaml 的 name 是合法 Python 标识符",
    bool(meta_name) and meta_name.isidentifier(),
    meta_name or "缺 name",
)
check(
    "metadata.yaml.name == main.PLUGIN_NAME",
    meta_name == const_name,
    f"{meta_name} vs {const_name}",
)
check(
    "@register 的插件名 == metadata.yaml.name", reg_name == meta_name, f"{reg_name} vs {meta_name}"
)
check("市场展示名放 display_name（不占用 name）", "display_name:" in meta)

print()
if FAILED:
    print(f"✗ {len(FAILED)} 项失败：" + "、".join(FAILED))
    sys.exit(1)
print("✓ 市场规范合规守卫全部通过")
