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
import io
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

import yaml
from PIL import Image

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
    src = p.read_text(encoding="utf-8")
    for i, line in enumerate(src.splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if "logging.getLogger(" in line or re.match(r"^(?:import|from)\s+logging\b", stripped):
            offenders.append(f"{p.relative_to(ROOT)}:{i}")
    tree = ast.parse(src, filename=str(p))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(
            a.name == "logging" or a.name.startswith("logging.") for a in node.names
        ):
            tag = f"{p.relative_to(ROOT)}:{node.lineno}"
            if tag not in offenders:
                offenders.append(tag)
        elif isinstance(node, ast.ImportFrom) and (
            node.module == "logging" or (node.module or "").startswith("logging.")
        ):
            tag = f"{p.relative_to(ROOT)}:{node.lineno}"
            if tag not in offenders:
                offenders.append(tag)
check(
    "运行期代码无 logging.getLogger / import logging / from logging",
    not offenders,
    "、".join(offenders),
)

lc = ROOT / "core" / "logging_compat.py"
check(
    "日志出口收敛在 core/logging_compat.py",
    lc.is_file() and "from astrbot.api import logger" in lc.read_text(encoding="utf-8"),
)
check(
    "main.py 的日志同样来自 astrbot.api.logger",
    "from .core.logging_compat import logger" in (ROOT / "main.py").read_text(encoding="utf-8")
    and "ProfileLogger(logger, PROFILE.log_prefix)" in lc.read_text(encoding="utf-8"),
)

# ---------------------------------------------------------------------------
# 2. 数据位置：写盘一律落到运行期目录（data/plugin_data/<插件名>）
# ---------------------------------------------------------------------------
main_src = (ROOT / "main.py").read_text(encoding="utf-8")
# 同时检查统一入口和所有来源，避免拆出实现后守卫失效。
source_files = [ROOT / "core/api_client.py", *sorted((ROOT / "core/sources").rglob("*.py"))]
api_src = "\n".join(p.read_text(encoding="utf-8") for p in source_files)

check(
    "main.py 用 AstrBot 官方数据目录 API（StarTools.get_data_dir）",
    "StarTools.get_data_dir(" in main_src and "_resolve_data_dir" in main_src,
)
check(
    "用户数据（组设置/订阅/卡片缓存）挂在运行期数据目录下",
    # 版式无关（2026-10-04 ruff format 后改）：构造调用可能被折行，用正则容忍 \s*
    bool(re.search(r'GroupStore\(\s*data_dir / "groups\.json"', main_src))
    and bool(re.search(r'SubscriptionStore\(\s*data_dir / "subscriptions\.json"', main_src))
    and bool(re.search(r'BUNDLE\.renderer\(\s*data_dir / "cards"', main_src)),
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
check("所有来源的运行期快照不再指向包内 core/data", not stale, "、".join(stale))
check(
    "所有来源写盘统一经 core.paths.write_path",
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
    files = {
        "metadata.yaml": b"version: v1.3.6\n",
        market.MANIFEST_PATH: (ROOT / market.MANIFEST_PATH).read_bytes(),
    }
    args = ["make_market_zip.py", "--github-archive", "--public-checkout"]
    old_cwd = Path.cwd()
    try:
        os.chdir(checkout)
        with (
            patch.object(market, "ROOT", checkout),
            patch.object(market, "EXPECTED_STAGE_FILES", len(files)),
            patch.object(market, "EXPECTED_MARKET_ENTRIES", len(files)),
            patch.object(market, "verify_release_wheels", return_value=100) as pypi_check,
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
            check(
                "PyPI 对拍读取公开提交的 OCR 清单且仅校验有效输出目标",
                pypi_check.call_count == 1
                and pypi_check.call_args.args == (files[market.MANIFEST_PATH],),
            )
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
from core.profile import PROFILE  # noqa: E402

m_reg = re.search(r'@register\(\s*(?:"([^"]+)"|(PLUGIN_NAME))', main_src)
m_const = re.search(r'^PLUGIN_NAME = (?:"([^"]+)"|(PROFILE\.plugin_id))', main_src, re.M)
const_name = (m_const[1] or PROFILE.plugin_id) if m_const else ""
reg_name = (m_reg[1] or const_name) if m_reg else ""
check("身份配置与目录声明一致", PROFILE.plugin_id == meta_name)
registration_authors = [
    node.args[1]
    for node in ast.walk(ast.parse(main_src))
    if isinstance(node, ast.Call)
    and isinstance(node.func, ast.Name)
    and node.func.id == "register"
    and len(node.args) >= 2
]
check(
    "清单、安装配置和注册入口使用同一作者",
    yaml.safe_load(meta)["author"] == PROFILE.author
    and bool(PROFILE.author.strip())
    and len(registration_authors) == 1
    and ast.unparse(registration_authors[0]) in ("PROFILE.author", repr(PROFILE.author)),
)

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

with Image.open(ROOT / "logo.png") as logo:
    check(
        "市场图标采用 256 × 256 透明 PNG",
        (logo.format, logo.mode, logo.size) == ("PNG", "RGBA", (256, 256)),
    )
    alpha = logo.convert("RGBA").getchannel("A")
    histogram = alpha.histogram()
    width, height = logo.size
    check(
        "图标四角透明，主体和留白都可见",
        all(alpha.getpixel((x, y)) == 0 for x in (0, width - 1) for y in (0, height - 1))
        and histogram[0] > width * height * 0.25
        and sum(histogram[240:]) > width * height * 0.1,
    )

from scripts import fetch_font, smoke_all  # noqa: E402


def font_response(content: bytes, length: int | None = None):
    response = io.BytesIO(content)
    response.headers = {} if length is None else {"Content-Length": str(length)}
    return response


with tempfile.TemporaryDirectory() as tmp:
    fonts = Path(tmp)
    dst = fonts / "font.ttc"
    sentinel = fonts / "example.txt"
    sentinel.write_bytes(b"example")
    (fonts / "font.ttc.part").symlink_to(sentinel)
    url = "https://example.invalid/font.ttc"
    valid = b"ttcf" + b"font"
    with patch.multiple(fetch_font, MIN_FONT_BYTES=4, MAX_FONT_BYTES=16):
        with patch.object(urllib.request, "urlopen", return_value=font_response(valid, 8)):
            check("字库下载以独占临时目录写入", fetch_font._download(url, dst))
        check("字库下载保留既有链接指向的文件", sentinel.read_bytes() == b"example")
        for label, response in (
            ("声明超过上限", font_response(b"", 17)),
            ("实际响应超过上限", font_response(b"ttcf" + b"x" * 13)),
            ("响应短于声明", font_response(valid, 12)),
            ("格式错误", font_response(b"html")),
        ):
            with patch.object(urllib.request, "urlopen", return_value=response):
                check(f"字库下载拒绝{label}", not fetch_font._download(url, dst))
            check(f"{label}后保留已有字库", dst.read_bytes() == valid)
        check("字库下载清理临时目录", not list(fonts.glob(".font-*")))


def panel_open(request, timeout):
    if request.get_header("Authorization"):
        return nullcontext(Mock(status=200))
    raise urllib.error.HTTPError(request.full_url, 401, "", {}, io.BytesIO())


opener = Mock()
opener.open.side_effect = panel_open
with (
    patch.object(smoke_all, "FAIL_PARSE", []),
    patch.object(smoke_all, "_panel_token", return_value="example"),
    patch.object(urllib.request, "build_opener", return_value=opener) as build,
):
    smoke_all.phase_panel()
    proxy, redirect = build.call_args.args
    check("面板冒烟关闭环境代理", proxy.proxies == {})
    check(
        "面板冒烟拒绝重定向",
        redirect.redirect_request(None, None, 302, "", {}, "https://example.invalid/") is None,
    )
    check("面板鉴权与匿名检查各运行三次", opener.open.call_count == 6 and not smoke_all.FAIL_PARSE)

if (ROOT / "scripts/ops/fix_plugin_deps.py").is_file():
    from scripts.ops import fix_plugin_deps

    parse_name = fix_plugin_deps.distribution_name
    check("依赖脚本提取并规范化普通发行包名", parse_name("My.Package_name") == "my-package-name")
    check(
        "依赖脚本接受版本、额外依赖和标记声明",
        parse_name('demo[extra] ~= 1.2, <2; python_version >= "3.10"') == "demo",
    )
    check(
        "依赖脚本拒绝选项、路径、来源引用及自由文本",
        all(
            parse_name(line) is None
            for line in (
                "--requirement deps.txt",
                "./example",
                "demo @ https://example.invalid",
                "demo extra",
            )
        ),
    )
    with tempfile.TemporaryDirectory() as temp:
        ops_data = Path(temp) / "test's data"
        for plugin, requirements in (
            ("enabled", "My.Package_name>=1.0\ndemo[extra]\n./not-a-package\n"),
            ("disabled", "other\n"),
        ):
            directory = ops_data / "plugins" / plugin
            directory.mkdir(parents=True)
            (directory / "requirements.txt").write_text(requirements, encoding="utf-8")
        disabled = Mock(returncode=0, stdout='["data.plugins.disabled.main"]')
        missing = Mock(returncode=0, stdout='["demo", "my-package-name"]')
        installed = Mock(returncode=0)
        with patch.dict(os.environ, ASTRBOT_DATA=str(ops_data), ASTRBOT_CONTAINER="example"):
            with patch.object(subprocess, "run", side_effect=[disabled, missing]) as run:
                check("依赖脚本默认只读", fix_plugin_deps.main([]) == 0 and run.call_count == 2)
                read_command, check_command = [call.args[0] for call in run.call_args_list]
                check(
                    "数据库路径作为 Python 独立参数传入",
                    read_command[-1] == str(ops_data / "data_v4.db")
                    and read_command[-2] == fix_plugin_deps.READ_DISABLED,
                )
                check(
                    "只检测启用插件中的合法发行包名",
                    check_command[-3:] == [fix_plugin_deps.FIND_MISSING, "demo", "my-package-name"],
                )
            unavailable = Mock(returncode=1, stdout="[]")
            with patch.object(subprocess, "run", return_value=unavailable) as run:
                check(
                    "禁用清单不可读时 --apply 提前中止且不调用 Docker",
                    fix_plugin_deps.main(["--apply"]) == 1
                    and run.call_count == 1
                    and run.call_args.args[0][2:5] == ["python3", "-I", "-c"],
                )
            invalid = Mock(returncode=0, stdout="{}")
            with patch.object(subprocess, "run", return_value=invalid) as run:
                check(
                    "禁用清单结构无效时只读检查提前中止",
                    fix_plugin_deps.main([]) == 1 and run.call_count == 1,
                )
            with patch.object(subprocess, "run", side_effect=[missing, installed]) as run:
                check(
                    "依赖脚本只在授权参数下后台安装",
                    fix_plugin_deps.main(["--all", "--apply"]) == 0,
                )
                command = run.call_args.args[0]
                check(
                    "后台安装使用固定 Python 入口和独立包名参数",
                    command[:9]
                    == [
                        "sudo",
                        "-n",
                        "docker",
                        "exec",
                        "-d",
                        "example",
                        "python",
                        "-c",
                        fix_plugin_deps.INSTALL,
                    ]
                    and command[-2:] == ["demo", "my-package-name"],
                )
                first = run.call_args_list[0].args[0]
                check(
                    "全量模式直接检查 Docker 并包含禁用插件",
                    first[2:4] == ["docker", "exec"] and first[-1] == "other",
                )
            foreign = Mock(returncode=0, stdout='["unknown"]')
            with patch.object(subprocess, "run", return_value=foreign) as run:
                check(
                    "容器检测返回未知包时取消安装",
                    fix_plugin_deps.main(["--all", "--apply"]) == 1 and run.call_count == 1,
                )

print()
if FAILED:
    print(f"✗ {len(FAILED)} 项失败：" + "、".join(FAILED))
    sys.exit(1)
print("✓ 市场规范合规守卫全部通过")
