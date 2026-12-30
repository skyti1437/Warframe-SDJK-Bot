# -*- coding: utf-8 -*-
"""版本号一致性守卫（python3 tests/test_version_consistency.py）

抬版本时要同时改 metadata.yaml、main.py 的 ``@register`` 版本、卡片水印三处，
曾经因为漏改导致卡片水印停在旧号上。这里把「单一来源」钉住：

* ``core/__init__.py:__version__`` 是主版本来源；
* ``core/render.WATERMARK_VERSION`` 必须由它派生（主次版本）；
* ``metadata.yaml`` 的 ``version`` 与 ``@register`` 的版本必须一致。
"""

from __future__ import annotations

import edition
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import __version__ as CORE_VERSION  # noqa: E402
from core import __brand__ as BRAND  # noqa: E402
from core import __brand_card__ as BRAND_CARD  # noqa: E402
from host.views import select  # noqa: E402
from core import render as R  # noqa: E402
from core.ui_messages import ui  # noqa: E402

FAILED: list[str] = []


def check(name: str, cond: bool, detail: str = ""):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  -> {detail}" if detail and not cond else ""))
    if not cond:
        FAILED.append(name)


MM = ".".join(str(CORE_VERSION).split(".")[:2])  # 1.3.0 -> 1.3

check(
    "core.__version__ 形如 X.Y.Z",
    bool(re.fullmatch(r"\d+\.\d+\.\d+", str(CORE_VERSION))),
    str(CORE_VERSION),
)
check(
    "卡片水印版本由 core.__version__ 派生（完整三位）",
    R.WATERMARK_VERSION == str(CORE_VERSION),
    f"{R.WATERMARK_VERSION} vs {CORE_VERSION}",
)
# 水印/品牌断言一律用**派生值**比较（不写死品牌）：2026-09-18 换品牌时因为断言
# 写死品牌名，改名连带崩了测试；2026-09-19 改名时改为从 core.__brand__ 派生。
check("水印串含派生版本", R.WATERMARK.endswith(R.WATERMARK_VERSION), R.WATERMARK)
check(
    "水印含卡片短品牌（派生自 core.__brand_card__）",
    BRAND_CARD in R.WATERMARK,
    f"{R.WATERMARK} 不含 {BRAND_CARD}",
)
check(
    "卡片短品牌与当前版本的水印约定一致",
    (BRAND_CARD == "SDJK VOID" and BRAND == "Warframe SDJKBOT · 虚空")
    if edition.MODERN
    else BRAND_CARD in BRAND.replace(" ", ""),
    f"{BRAND} / {BRAND_CARD}",
)
check(
    "各语言的插件展示名保留游戏名，卡片仍使用短水印",
    all(
        name.startswith("Warframe ")
        for name in [BRAND, *edition.PROFILE.get("display_names", {}).values()]
    ),
)
check(
    "展示名与短品牌都是非空字符串",
    isinstance(BRAND, str)
    and bool(BRAND.strip())
    and isinstance(BRAND_CARD, str)
    and bool(BRAND_CARD.strip()),
    f"{BRAND!r} / {BRAND_CARD!r}",
)

meta = (ROOT / "metadata.yaml").read_text(encoding="utf-8")
m = re.search(r"^version:\s*v?([\d.]+)\s*$", meta, re.M)
check("metadata.yaml 有 version 字段", bool(m))


def _mm(v: str) -> str:
    """取主次版本 —— AstrBot 插件市场规范要求三位 semver（2.0.0），
    而 core.__version__ 也是三位；旧断言写死两位（2.0）会在开源包里误报。"""
    parts = (v or "").lstrip("v").split(".")
    return ".".join(parts[:2]) if len(parts) >= 2 else (v or "")


check(
    "metadata.yaml 版本 == core 主次版本",
    bool(m) and _mm(m.group(1)) == MM,
    m.group(1) if m else "?",
)


# ★ metadata 的 ``name`` 必须是**合法 Python 标识符**：AstrBot 4.x 用它当
#   插件模块名来 import（star_manager._validate_importable_name 会校验
#   `name.isidentifier()`）。2026-09-18 实测：服务端那份写成了显示名
#   「Warframe 查询助手」，带空格 → 从仓库/zip 安装时直接抛
#   「metadata 文件中 name 不是合法的模块名称」而失败。
#   显示名要放 ``display_name`` 字段，别占用 name。
def _meta_name(text: str) -> str:
    """取 metadata 的 name —— 用逐行解析而不是正则。

    用正则写过一版（`^name:` + 空白通配），但经 heredoc 落盘后正则里的
    反斜杠被吞成 `//s`，匹配恒为空 → 断言假失败。逐行解析没有转义问题。
    """
    for line in (text or "").splitlines():
        if line.startswith("name:"):
            return line.split(":", 1)[1].strip()
    return ""


mn = _meta_name(meta)
check(
    "metadata.yaml 的 name 是合法模块名（可被 importlib 加载）",
    bool(mn) and mn.isidentifier(),
    mn or "缺 name 字段",
)
check("显示名放 display_name，不占用 name 字段", "display_name:" in meta, "缺 display_name")


def check_panel_metadata(text, root):
    data = yaml.safe_load(text)
    profile = json.loads((root / "profile.json").read_bytes())
    repo = profile["repository"]
    modern = profile["shell"] == "ui_modern"
    check(
        "宿主最低版本范围", data.get("astrbot_version") == (">=4.30.0,<5" if modern else ">=4.0.0")
    )
    check("市场分类为游戏 slug", data["category"] == "game")
    check("入口声明和当前插件标识一致", data["name"] == profile["plugin_id"] == edition.PLUGIN_ID)
    pages = [
        {
            "name": "00-sdjk",
            "target": "plugin_page",
            "title": "SDJK · 虚空运维面板" if modern else "SDJKBOT 运维面板",
        }
    ]
    if modern:
        pages.append({"name": "expedition", "target": "plugin_page", "title": "遗物远征"})
    specs = pages + [spec for spec, _ in select().bindings()]
    check("视图目标、标题、版本和动作与处理器契约一致", data["views"] == specs)
    entries = sorted(entry.parent.name for entry in (root / "views").glob("*/index.html"))
    declarations = {spec["name"]: spec["target"] for spec in specs}
    check(
        "旧宿主分组运维入口排第一，视图无遗漏",
        entries == sorted(declarations)
        and entries[0] == "00-sdjk"
        and len(entries) == (8 if modern else 3),
    )
    check(
        "新版侧栏只列当前版本的独立页面",
        [name for name in entries if declarations.get(name, "plugin_page") == "plugin_page"]
        == [row["name"] for row in pages],
    )
    for spec in specs:
        check(
            f"{spec['name']} 有视图入口", (root / "views" / spec["name"] / "index.html").is_file()
        )
    check(
        "新旧运维面板入口逐字节一致",
        (root / "pages/sdjk/index.html").read_bytes()
        == (root / "views/00-sdjk/index.html").read_bytes(),
    )
    for locale in (root / ".astrbot-plugin/i18n").glob("*.json"):
        catalog = json.loads(locale.read_text(encoding="utf-8"))
        if locale.stem == "zh-CN":
            check(
                "视图中文标题与声明一致",
                all(catalog["views"][spec["name"]]["title"] == spec["title"] for spec in specs),
            )
        view = catalog["views"]["00-sdjk"]
        check(
            f"{locale.stem} 新旧面板标题与简介相同",
            view == catalog["pages"]["sdjk"]
            and all(
                isinstance(view.get(k), str) and view[k].strip() for k in ("title", "description")
            ),
        )
    check("公开主页与问题跟踪链接", data["links"] == {"homepage": repo, "issues": repo + "/issues"})
    check(
        "更新日志指向公开原始 Markdown",
        data["changelog_url"]
        == repo.replace("github.com", "raw.githubusercontent.com") + "/main/CHANGELOG.md",
    )


check_panel_metadata(meta, ROOT)

# 开源包那份（由 dist/package_release.py 生成）同样要合法
oss_meta = ROOT / "dist" / "opensource" / "astrbot_plugin_warframe_sdjkbot" / "metadata.yaml"
if oss_meta.exists():
    om = oss_meta.read_text(encoding="utf-8")
    omn = _meta_name(om)
    check(
        "开源包 metadata.yaml 的 name 也是合法模块名",
        bool(omn) and omn.isidentifier(),
        omn or "缺 name 字段",
    )
    # 开源包的 metadata 是 dist/package_release.py 的 _oss_metadata() **整体生成**的
    # （不是拷贝源文件），所以品牌/版本最容易在这里漏改 —— 钉住。
    check(
        "★ 开源包 metadata.yaml 的 display_name == core.__brand__",
        any(
            ln.split(":", 1)[1].strip() == BRAND
            for ln in om.splitlines()
            if ln.startswith("display_name:")
        ),
        "开源包展示名未跟随品牌（改 dist/package_release.py::_oss_metadata）",
    )
    check_panel_metadata(om, oss_meta.parent)
    omm = re.search(r"^version:\s*v?([\d.]+)\s*$", om, re.M)
    # ★ 2026-10-04（v1.1.4 发版实测）：原先只比「主次版本」，补丁号漂移抓不住 ——
    #   `_oss_metadata()` 把版本写死成 v1.1.3，抬到 v1.1.4 后 stage/metadata.yaml
    #   与市场 zip 文件名都停在旧号，而本测试仍绿。改为**完整三位**逐字比对。
    check(
        "★ 开源包 metadata.yaml 的版本 == core.__version__（完整三位）",
        bool(omm) and omm.group(1) == str(CORE_VERSION),
        omm.group(1) if omm else "?",
    )

# ★ CHANGELOG.md 是 AstrBot 面板「更新日志」页与插件市场「更新日志」Tab 的数据源。
#   没有它，市场那片是空的 —— 所以把它变成硬性守卫：发版必须补一条。
changelog = ROOT / "CHANGELOG.md"
check("★ CHANGELOG.md 存在（市场「更新日志」Tab 的数据源）", changelog.exists())
if changelog.exists():
    ctext = changelog.read_text(encoding="utf-8")
    check(
        "★ CHANGELOG.md 含当前版本条目",
        f"## v{CORE_VERSION}" in ctext,
        f"缺「## v{CORE_VERSION}」（发版时忘了写更新日志）",
    )
    check(
        "CHANGELOG.md 最新条目排在最前",
        ctext.index(f"## v{CORE_VERSION}")
        < min(
            [ctext.index(f"## v{v}") for v in ("1.0.2", "1.0.1", "1.0.0") if f"## v{v}" in ctext]
            or [10**9]
        ),
        "版本未按从新到旧排列",
    )
    _first_ver = re.search(r"^## (v[\d.]+)", ctext, re.M)
    check(
        "★ CHANGELOG 首条版本 == 当前版本（发版必补首条，2026-09-21 升级为强等）",
        bool(_first_ver) and _first_ver.group(1) == f"v{CORE_VERSION}",
        f"首条 {_first_ver.group(1) if _first_ver else '无版本标题'} vs v{CORE_VERSION}",
    )

changelog_en = ROOT / "CHANGELOG.en.md"
check("★ CHANGELOG.en.md 存在（英文更新日志）", changelog_en.exists())
if changelog_en.exists():
    cetext = changelog_en.read_text(encoding="utf-8")
    check(
        "★ CHANGELOG.en.md 含当前版本条目",
        f"## v{CORE_VERSION}" in cetext,
        f"缺「## v{CORE_VERSION}」（发版时忘了同步英文更新日志）",
    )
    check(
        "CHANGELOG.en.md 最新条目排在最前",
        cetext.index(f"## v{CORE_VERSION}")
        < min(
            [cetext.index(f"## v{v}") for v in ("1.0.2", "1.0.1", "1.0.0") if f"## v{v}" in cetext]
            or [10**9]
        ),
        "英文更新日志版本未按从新到旧排列",
    )
    _first_ver_en = re.search(r"^## (v[\d.]+)", cetext, re.M)
    check(
        "★ CHANGELOG.en.md 首条版本 == 当前版本",
        bool(_first_ver_en) and _first_ver_en.group(1) == f"v{CORE_VERSION}",
        f"首条 {_first_ver_en.group(1) if _first_ver_en else '无版本标题'} vs v{CORE_VERSION}",
    )

# 中英文 README 和发行模板首行都包含版本号，分别核对以免打包沿用旧版。
# 开源树（无 dist/）：README.md 本身就是 OPENSOURCE_README 模板的产物，两份门面模板不随包
# ⇒ 只查真实 README；私有树有 dist/ 时模板缺失照常判失败。
_HAS_DIST = (ROOT / "dist").is_dir()
if not _HAS_DIST:
    print("[SKIP] dist/ 门面模板（OPENSOURCE_README / SDJKwfbot_README）不在开源树，改查 README.md")
for _rd, _tag in (
    (ROOT / "README.md", "工作树 README"),
    (ROOT / "README.en.md", "README.en"),
    *(
        (
            (ROOT / "dist" / "OPENSOURCE_README.md", "dist/OPENSOURCE_README"),
            (ROOT / "dist" / "SDJKwfbot_README.md", "dist/SDJKwfbot_README"),
        )
        if _HAS_DIST
        else ()
    ),
):
    if not _rd.exists():
        check(f"★ {_tag} 存在", False, str(_rd))
        continue
    _first_line = _rd.read_text(encoding="utf-8").splitlines()[:1]
    _first_line = _first_line[0] if _first_line else ""
    check(
        f"★ {_tag} 首行标题含当前版本",
        bool(re.search(rf"(?<!\w)v{re.escape(str(CORE_VERSION))}(?![\d.])", _first_line)),
        f"{_first_line!r} 不含 v{CORE_VERSION}",
    )

main_src = (ROOT / "main.py").read_text(encoding="utf-8")
# 版式无关（2026-10-04 ruff format 全仓重排后改）：只要求「@register(...) 里最后一个
# 版本形态字面量」——参数可能并成一行也可能逐行排，旧正则写死了逐行形态会漏匹配。
m2 = re.search(r'@register\([^)]*"([\d.]+)"\s*,?\s*\)', main_src)
check(
    "@register 版本与 core.__version__ 完全一致（四处联动强断言）",
    bool(m2) and m2.group(1) == str(CORE_VERSION),
    m2.group(1) if m2 else "?",
)
# 卡片标题已经不写死品牌名（用 f"{BRAND}" 引用常量），所以这两条改成：
#   ① 断言源码里确实用常量拼标题（防止有人又写死）
#   ② 断言 metadata 的展示名与常量一致（改名时最容易漏的一处）
# 2026-09-24 用法速查自查：状态卡标题的**版本号**也从写死改为引用派生常量。
#   原写法 `Reply(f"{BRAND} 1.0"` 靠这里的 MM 字面量比对当「抬版本绊线」，
#   但水印本就派生自 core.__version__ —— 标题再写死一份等于两个版本源，
#   抬到 1.1 时同一张卡上水印 1.1 / 标题 1.0 会打架。现在两处同源。
# 2026-10-04 版式无关化：ruff format 会把 Reply(...) 拆行，只认标题 f-string 本体。
check(
    "状态卡标题版本引用派生常量（不写死）",
    'f"{PROFILE.display_brand(i18n.current_lang())} {WATERMARK_VERSION}"' in main_src,
    "状态卡标题未引用 core.render.WATERMARK_VERSION",
)
check(
    "main.py 卡片标题里没有写死的版本号",
    not re.search(r"\{BRAND\}\s*[\d.]+", main_src),
    "发现写死的版本字面量（应引用 WATERMARK_VERSION）",
)
check(
    "帮助卡标题用品牌常量",
    'i18n.format_ui("help.title", brand=PROFILE.display_brand(i18n.current_lang()))' in main_src
    and ui("help.title", "zh", brand=BRAND) == f"{BRAND} 指令一览",
    "帮助卡标题应从品牌常量和语言模板生成",
)
check(
    "★ metadata.yaml 的 display_name == core.__brand__",
    any(
        ln.split(":", 1)[1].strip() == BRAND
        for ln in meta.splitlines()
        if ln.startswith("display_name:")
    ),
    f"display_name 与 {BRAND!r} 不一致",
)
check(
    "★ metadata.yaml 的 desc 以品牌名开头",
    yaml.safe_load(meta)["desc"].startswith(BRAND + (" · " if edition.MODERN else "：")),
    "desc 首词未跟随品牌",
)

# ---------------------------------------------------------------------------
# 主指令数校验
# ---------------------------------------------------------------------------
# 背景：删「对话助手」（54→53）时，**门面文案**里写死的「54」没跟着变 ——
# `dist/package_release.py::_oss_metadata()` 的 desc、`dist/OPENSOURCE_README.md`、
# `docs/项目总览.md`。而市场件是**直接打包现成 stage** 的（`make_market_zip.py`
# 读 `dist/opensource/…`）⇒ 不重建 stage 就会带着旧数字发出去。
# 这三处从此由本用例钉住：数字 != len(COMMAND_ALIASES) 直接测试失败。
from core.parser import COMMAND_ALIASES  # noqa: E402

_N_CMD = len(COMMAND_ALIASES)
_N_ALIAS = sum(len(v) for v in COMMAND_ALIASES.values())


def _num(text: str, pattern: str):
    _m = re.search(pattern, text)
    return int(_m.group(1)) if _m else None


_OSS_README_SRC = ROOT / "dist" / "OPENSOURCE_README.md" if _HAS_DIST else ROOT / "README.md"
_oss_readme = _OSS_README_SRC.read_text(encoding="utf-8")
_got = _num(_oss_readme, r"共 \*\*(\d+) 个主指令\*\*")
check(
    f"★ {_OSS_README_SRC.relative_to(ROOT).as_posix()} 的主指令数 == {_N_CMD}",
    _got == _N_CMD,
    str(_got),
)
_OVERVIEW = ROOT / "docs" / "项目总览.md"
if _OVERVIEW.is_file():
    _overview = _OVERVIEW.read_text(encoding="utf-8")
    _c = _num(_overview, r"\*\*(\d+) 个主指令 /")
    _a = _num(_overview, r"个主指令 / (\d+) 个别名")
    check(
        f"★ docs/项目总览.md 规模数字 == {_N_CMD} 主指令 / {_N_ALIAS} 别名",
        _c == _N_CMD and _a == _N_ALIAS,
        f"{_c} / {_a}",
    )
elif _HAS_DIST:
    check("★ docs/项目总览.md 存在（私有树）", False, str(_OVERVIEW))
else:
    print("[SKIP] docs/项目总览.md 是内部文档，不在开源树")

_PKG = ROOT / "dist" / "package_release.py"
if _PKG.exists():
    sys.path.insert(0, str(ROOT / "dist"))
    import package_release as _P  # noqa: E402

    check(
        "★ 门面 desc 的主指令数动态取自 COMMAND_ALIASES（不写死）",
        "_command_count()" in _PKG.read_text(encoding="utf-8"),
        "desc 未引用 _command_count()",
    )
    generated_metadata = _P._oss_metadata()
    check_panel_metadata(generated_metadata, ROOT)
    _desc_n = _num(generated_metadata, r"\*\*(\d+) 个主指令\*\*")
    check(f"★ _oss_metadata() 渲染出的主指令数 == {_N_CMD}", _desc_n == _N_CMD, str(_desc_n))
else:
    print("[SKIP] dist/package_release.py 不在当前副本内（开源包不带 dist/）")

print()
if FAILED:
    print(f"✗ {len(FAILED)} 项失败：" + "、".join(FAILED))
    sys.exit(1)
print("✓ 全部通过")
