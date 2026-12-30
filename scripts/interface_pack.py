"""在本机创建、校验、预览及导出 SDJK 界面包 v2。工具不连接机器人和上游。"""

from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager
import json
from pathlib import Path
import secrets
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from presentation.interfaces import archive, catalog, samples, schema, templates  # noqa: E402

Fonts = samples.PreviewFonts


def font_path(selected):
    if selected:
        if not selected.is_file():
            raise ValueError("未找到指定字库，请检查 --font 文件路径")
        return selected
    options = [
        ROOT / "core/data/fonts/NotoSansCJKsc-Subset-Regular.otf",
        ROOT / "fonts/NotoSansCJKsc-Subset-Regular.otf",
        Path("/System/Library/Fonts/PingFang.ttc"),
        Path("/System/Library/Fonts/STHeiti Light.ttc"),
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
    ]
    for path in options:
        if path.is_file():
            return path
    raise ValueError("请用 --font 指定可商用或已获许可的中文字库")


def load(source):
    if source.is_dir():
        return archive.read_folder(source)
    if not source.is_file():
        raise ValueError("找不到输入。请填写项目目录或 ZIP 文件路径")
    schema.require(
        not source.is_symlink() and source.stat().st_size <= archive.MAX_ZIP, "zip", "size"
    )
    return archive.unpack(source.read_bytes())


def check_destination(target, source=None):
    if target.exists() or target.is_symlink():
        raise ValueError("输出路径已存在，请换一个新名称。已有文件保持不变")
    if source and source.is_dir() and target.resolve().is_relative_to(source.resolve()):
        raise ValueError("请把输出放到项目目录外，避免下次检查把结果读作界面包内容")


@contextmanager
def staging(target):
    # 先试排全部页面。出现字段或布局错误时，作者可改好后原样重试。
    check_destination(target)
    with tempfile.TemporaryDirectory(prefix="sdjk-preview-") as folder:
        staged = Path(folder)
        yield staged
        if any(staged.iterdir()):
            shutil.copytree(staged, target)


def write_sources(pack, target):
    with staging(target) as folder:
        for path, doc in pack.document().items():
            destination = folder / path
            destination.parent.mkdir(exist_ok=True, parents=True)
            destination.write_bytes(
                base64.b64decode(doc) if path.endswith(".png") else archive.serialize(doc)
            )


def inspect(pack, fonts, *, route=None, lang=None, case="normal", out=None, stress=False):
    from presentation.interfaces.paint import Painter

    reports = []
    routes = pack.manifest["cards"]
    if route is not None and route not in routes:
        raise ValueError("该包没有指定卡片。可预览的卡片为 " + (", ".join(routes) or "无"))
    selected = [route] if route else routes
    if out and not selected:
        raise ValueError("此包只包含交互视图或面板。请在插件的界面工坊中预览")
    if selected and not stress and not any(case in catalog.cases_for(key) for key in selected):
        allowed = dict.fromkeys(v for k in selected for v in catalog.cases_for(k))
        raise ValueError(f"所选卡片不支持场景 {case}。可选场景为 " + ", ".join(allowed))
    for code in [lang] if lang else catalog.LANGS:
        for key in selected:
            cases = catalog.cases_for(key)
            if not stress and case not in cases:
                continue
            for variant in cases if stress else (case,):
                sheet = samples.sample(key, code, variant)
                doc = pack.docs.get(f"cards/{sheet.route}.json")
                common = dict(route=key, lang=code, case=variant)
                if doc is None:
                    reports.append(dict(**common, native=True))
                    continue
                pages = sheet.pages(doc)
                for n, page in enumerate(pages, 1):
                    name = f"{key}-{code}-{n}.png"
                    painter = Painter(pack, fonts.for_sample(code), page)
                    try:
                        with painter.render() as image:
                            if out:
                                image.save(out / name)
                            reports.append(
                                dict(
                                    **common,
                                    file=name if not stress else f"{variant}/{name}",
                                    page=n,
                                    pages=len(pages),
                                    width=image.width,
                                    height=image.height,
                                    wraps=painter.wraps,
                                    rows=len(page.rows),
                                )
                            )
                    except schema.Invalid as exc:
                        where = f"cards/{sheet.route}.json ({code} / {variant} / {n})"
                        raise schema.Invalid(where, exc.reason, exc.detail) from exc
    return reports


def describe(route, lang):
    return {
        "route": route,
        "title": catalog.label(route, lang),
        "collection": next((k for k, v in catalog.COLLECTIONS.items() if route in v), "base"),
        "fields": {k: catalog.label(k, lang) for k in catalog.FIELDS[route]},
        "groups": catalog.GROUPS[route],
        "stats": catalog.METRICS[route],
        "scenarios": catalog.cases_for(route),
        "page_size": None if route in catalog.FIXED_PAGES else [12, 90],
    }


def create(args):
    check_destination(args.folder)
    if args.example and (args.card or args.id or args.author or args.name):
        raise ValueError("--example 仅用于复原示例，制作个人作品请去掉此参数")
    if args.collection and (args.example or args.card):
        raise ValueError("整组卡片请单独用 --collection，逐张选择请改用 --card")
    chosen = catalog.COLLECTIONS[args.collection] if args.collection else args.card
    draft = templates.starter(args.template, cards=chosen)
    if not args.example:
        meta = draft["manifest.json"]
        meta.update(
            id=args.id if args.id is not None else f"my-{args.template}-{secrets.token_hex(4)}",
            author=args.author if args.author is not None else "本地作者",
            name=args.name if args.name is not None else "我的界面",
        )
    pack = archive.compile_document(draft)
    write_sources(pack, args.folder)
    return pack


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="op", required=True)
    index = commands.add_parser("catalog", help="查看卡片字段、分组、统计和样例")
    index.add_argument("--route", choices=catalog.FIELDS)
    index.add_argument("--lang", choices=catalog.LANGS, default="zh")
    init = commands.add_parser("init", help="从起点创建一个新目录")
    init.add_argument("folder", type=Path)
    init.add_argument("--template", choices=("orbit", "index"), default="orbit")
    init.add_argument(
        "--card", action="append", choices=catalog.FIELDS, help="仅创建指定卡片，可重复"
    )
    init.add_argument("--collection", choices=catalog.COLLECTIONS, help="按场景创建整组卡片")
    init.add_argument("--id", help="自定唯一标识，留空自动生成")
    init.add_argument("--author", help="填写公开署名")
    init.add_argument("--name", help="填写显示名称")
    init.add_argument("--example", action="store_true", help="按原标识逐字节重建随附示例")
    for verb, help_text in (
        ("check", "检查目录或 ZIP，试排三种语言"),
        ("preview", "将模拟数据渲染到新目录"),
        ("build", "通过验证后写入新 ZIP"),
        ("unpack", "验证 ZIP 并保存为可编辑的新目录"),
    ):
        cmd = commands.add_parser(verb, help=help_text)
        cmd.add_argument("source", type=Path)
        if verb != "check":
            cmd.add_argument("out", type=Path)
        if verb != "unpack":
            cmd.add_argument("--font", type=Path)
            cmd.add_argument("--font-index", type=int, default=0)
        if verb == "check":
            cmd.add_argument("--stress", action="store_true", help="检查各卡片适用的所有场景和语言")
        if verb == "preview":
            cmd.add_argument("--lang", choices=catalog.LANGS)
            cmd.add_argument("--route", choices=catalog.FIELDS)
            cmd.add_argument("--case", choices=samples.CASES, default="normal")
    args = p.parse_args(argv)
    if args.op == "catalog":
        keys = [args.route] if args.route else list(catalog.FIELDS)
        print(json.dumps([describe(key, args.lang) for key in keys], ensure_ascii=False, indent=2))
        return
    pack = create(args) if args.op == "init" else load(args.source)
    result = {"pack": pack.info()}
    if hasattr(args, "out"):
        check_destination(args.out, args.source)
    if args.op == "unpack":
        write_sources(pack, args.out)
    elif args.op in ("preview", "check", "build"):
        fonts = (
            Fonts(font_path(args.font), args.font_index, regional=args.font is None)
            if pack.manifest["cards"]
            else None
        )
        if args.op == "preview":
            with staging(args.out) as folder:
                result["checks"] = inspect(
                    pack, fonts, route=args.route, lang=args.lang, case=args.case, out=folder
                )
        else:
            result["checks"] = inspect(pack, fonts, stress=getattr(args, "stress", False))
            if args.op == "build":
                if args.out.suffix.lower() != ".zip":
                    raise ValueError("输出文件名须以 .zip 结尾")
                args.out.parent.mkdir(exist_ok=True, parents=True)
                with args.out.open("xb") as out:
                    out.write(pack.raw)
    print(json.dumps(result, ensure_ascii=False, indent=2))


def feedback(exc):
    help_by_code = {
        "field": "请从 catalog 列出的字段中选择，注意大小写和拼写",
        "missing": "请补齐必需字段。分组标题也会占用一个字段",
        "duplicate": "同一字段只能出现一次，请同时检查分组标题与明细",
        "identifier": "标识应以小写英文字母开始，共 3 到 40 位，只用小写字母、数字或短横线",
        "unknown": "删除未支持的键，或核对它所属的组件",
        "inventory": "请让 manifest.json 的声明与列出的文件一致",
        "files": "界面包最多包含 28 份文件，建议按使用场景拆分",
        "contrast": "文字色与两个底色的对比度都须达到 4.5∶1",
        "height": "请降低每页行数或减少不必要的折行",
        "narrow": "请提高过窄字段的 weight，或把这一排拆成两排",
        "json": "请检查 JSON 语法，数字表示行号和列号",
    }
    return str(exc) + "\n" + help_by_code.get(exc.reason, "请按制作教程核对该处的格式")


if __name__ == "__main__":
    try:
        main()
    except schema.Invalid as e:
        print(feedback(e), file=sys.stderr)
        raise SystemExit(1)
    except (ValueError, ImportError, OSError) as e:
        print(e, file=sys.stderr)
        raise SystemExit(1)
