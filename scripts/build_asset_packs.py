"""从冻结的本地原料构建可复现的外部资产 ZIP。"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import zipfile
from difflib import unified_diff
from pathlib import Path

from build_font_subset import DATA, ROOT, open_sc_face
from build_tc_locale import BASES as TC_BASES
from build_tc_locale import METADATA as TC_METADATA
from build_tc_locale import encode, locale_members
from fontTools.ttLib import TTFont

sys.path.insert(0, str(ROOT))
from core.asset_packs import MANIFEST, OFFICIAL_BASE, parse_manifest  # noqa: E402
from core.i18n import strip_de_icons  # noqa: E402
from core.render import _TCFonts, _tc_cmap  # noqa: E402

VERSION = "1.0.0"
INITIAL_RELEASE = "assets-v1.0.0"
TC_RELEASE = "assets-v1.1.0"
WIKI_VERSION = "1.0.1"
WIKI_RELEASE = "assets-v1.2.1"
TC_LOCALE_VERSION = "1.1.1"
TC_LOCALE_RELEASE = "assets-v1.2.1"
WIKI_BASES = (
    "de/languages_en.json",
    "de/languages_zh.json",
    "de/name_en.json",
    "de/name_zh.json",
    "wiki_effect_zh.json",
)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def font_members(directory: Path) -> dict[str, bytes]:
    files = {"OFL.txt": (directory / "OFL.txt").read_bytes()}
    for face, weight, size in (("Regular", 400, 16437296), ("Bold", 700, 17002180)):
        with open_sc_face(directory / f"NotoSansCJK-{face}.ttc", weight) as font:
            assert len(font.getBestCmap()) == 44810
            stream = io.BytesIO()
            font.save(stream, reorderTables=True)
        data = stream.getvalue()
        if len(data) != size:
            raise ValueError(f"{face} 源字体字节数不符合冻结规格")
        files[f"NotoSansCJKsc-{face}.otf"] = data
    return files


def tc_font_members(directory: Path) -> dict[str, bytes]:
    license_text = (directory / "OFL.txt").read_bytes()
    if sha(license_text) != "457c9e3b87c391fae80d874875ddd1628a302ec12d4f4b6db7ee75c992b6d14d":
        raise ValueError("TC OFL 摘要")
    files = {"OFL.txt": license_text, "font-profile.txt": encode(dict(_TCFonts.PROFILE))}
    for style, weight, source_sha, expected in (
        (
            "Regular",
            400,
            "b76b0433203017ca80401b2ee0dd69350349871c4b19d504c34dbdd80541690a",
            "8c1ba1e07546a6fca4a54e876e04ddcc677f8ec8c6a655afe23abe58fbdcee3e",
        ),
        (
            "Bold",
            700,
            "faa5f3656a78b2e2d450d27fe8382c778bc2b6bb5ea29c986664a6a435056ceb",
            "d47eb2f08d49eb7953239fa19083c23b2c1e657dc573e77d53311e229e97ba24",
        ),
    ):
        raw = (directory / f"NotoSansCJK-{style}.ttc").read_bytes()
        if sha(raw) != source_sha:
            raise ValueError("TC 源字体摘要")
        with TTFont(
            io.BytesIO(raw), fontNumber=3, recalcBBoxes=False, recalcTimestamp=False
        ) as font:
            stream = io.BytesIO()
            font.save(stream, reorderTables=True)
        result = stream.getvalue()
        if sha(result) != expected or len(_tc_cmap(result)) != 44810:
            raise ValueError("TC 提取结果摘要")
        with TTFont(io.BytesIO(result)) as font:
            if (
                font["name"].getBestFamilyName() != _TCFonts.FAMILY
                or font["name"].getBestSubFamilyName() != style
                or font["OS/2"].usWeightClass != weight
            ):
                raise ValueError("TC 面或字重不匹配")
        files[_TCFonts.PROFILE[style.lower()]] = result
    return files


def wiki_members(directory: Path) -> dict[str, bytes]:
    files = {}
    for name, expected in (
        ("wiki_intro.json", "2005a33b19890cc6baab4d6f2dfd366893d40fa3e6c10b828ab32695ec0b5a1a"),
        ("wiki_intro_en.json", "311b416e02c32abb116a7e1a4125fe98a6bd72a1b5456eb7c35bb338f187f81b"),
    ):
        files[name] = (directory / name).read_bytes()
        if sha(files[name]) != expected:
            raise ValueError(f"首版 Wiki 冻结原料摘要不一致：{name}")
    english = json.loads(files["wiki_intro_en.json"])
    if english["source_sha256"]["wiki_intro.json"] != sha(files["wiki_intro.json"]):
        raise ValueError("英文 Wiki 原料绑定了不同的中文正文")
    return files


def build(
    pack_id, kind, files, bases, *, version, release_tag, panel_locale=None, locale_protocol=None
):
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w", compression=zipfile.ZIP_STORED) as archive:
        for path, data in sorted(files.items()):
            info = zipfile.ZipInfo(path, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            method = zipfile.ZIP_DEFLATED if kind == "locale" else zipfile.ZIP_STORED
            archive.writestr(info, data, compress_type=method, compresslevel=9)
    raw = result.getvalue()
    name = f"{pack_id}-{version}.zip"
    row = {
        "pack_id": pack_id,
        "kind": kind,
        "version": version,
        "schema": 1,
        "min_plugin_version": "1.3.6",
        "base_fingerprints": {path: sha((DATA / path).read_bytes()) for path in bases},
        "download_urls": [f"{OFFICIAL_BASE}/{release_tag}/{name}"],
        "archive_sha256": sha(raw),
        "archive_max_bytes": len(raw),
        "extracted_max_bytes": sum(map(len, files.values())),
        "files": [{"path": path, "sha256": sha(data)} for path, data in sorted(files.items())],
    }
    if panel_locale is not None:
        row["panel_locale"] = panel_locale
    if locale_protocol is not None:
        row["locale_protocol"] = locale_protocol
    return name, raw, row


def build_tc_locale(source):
    members, ledger = locale_members(source, DATA)
    terms = json.loads(members["terms.json"])
    for row in terms["values"].values():
        row[0], row[2] = strip_de_icons(row[0]), strip_de_icons(row[2])
    terms["base_names"] = {key: strip_de_icons(name) for key, name in terms["base_names"].items()}
    members["terms.json"] = encode(terms)
    display = {
        **{key: TC_METADATA[key] for key in ("id", "config_value", "html_lang", "native_name")},
        "font_pack_id": TC_METADATA["font"]["pack_id"],
        "download_hint": json.loads(members["panel.json"])["assets.download_hint"],
    }
    print(json.dumps(ledger, ensure_ascii=False, sort_keys=True))
    return build(
        "locale-tc",
        "locale",
        members,
        TC_BASES,
        version=TC_LOCALE_VERSION,
        release_tag=TC_LOCALE_RELEASE,
        panel_locale={
            **display,
            "suffixes": TC_METADATA["suffixes"],
            "aliases": TC_METADATA["aliases"],
        },
        locale_protocol=3,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--tc-source", type=Path)
    parser.add_argument("--font-dir", type=Path)
    parser.add_argument("--tc-only", action="store_true", help="只重建当前繁中语言包")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--check-manifest", type=Path)
    args = parser.parse_args()
    out = args.out.resolve()
    if out.is_relative_to(ROOT):
        parser.error("--out 必须位于仓库外")
    if args.tc_only:
        if not args.tc_source:
            parser.error("--tc-only 需要 --tc-source")
        pack = build_tc_locale(args.tc_source)
        return write_packs(out, [pack], merge_rows([pack]), args.check_manifest)
    if not args.source or not args.font_dir:
        parser.error("完整构建需要 --source 和 --font-dir")
    packs = [
        build(
            "fonts-sc-enhanced",
            "font",
            font_members(args.font_dir),
            (),
            version=VERSION,
            release_tag=INITIAL_RELEASE,
        ),
        build(
            "wiki-intro",
            "wiki",
            wiki_members(args.source),
            WIKI_BASES,
            version=WIKI_VERSION,
            release_tag=WIKI_RELEASE,
        ),
    ]
    if args.tc_source:
        tc_packs = (
            build_tc_locale(args.tc_source),
            build(
                "fonts-tc",
                "font",
                tc_font_members(args.font_dir),
                (),
                version=VERSION,
                release_tag=TC_RELEASE,
            ),
        )
        packs.extend(tc_packs)
    return write_packs(out, packs, merge_rows(packs), args.check_manifest)


def manifest_diff(frozen, rebuilt):
    return "".join(
        unified_diff(
            frozen.decode("utf-8").splitlines(keepends=True),
            rebuilt.decode("utf-8").splitlines(keepends=True),
            fromfile="frozen",
            tofile="rebuilt",
        )
    )


def merge_rows(packs):
    """保留全部历史描述符；已冻结版本的任何变化都必须使用新版本。"""
    raw = (DATA / MANIFEST).read_bytes()
    parse_manifest(raw)
    rows = json.loads(raw)["packs"]
    frozen = {(row["pack_id"], row["version"]): row for row in rows}
    for _, _, row in packs:
        key = row["pack_id"], row["version"]
        previous = frozen.get(key)
        if previous is not None:
            if previous != row:
                before, after = (
                    (json.dumps(value, indent=2) + "\n").encode() for value in (previous, row)
                )
                raise SystemExit(
                    f"冻结资产 {key[0]} {key[1]} 与构建结果不一致，必须使用新版本\n"
                    + manifest_diff(before, after)
                )
        else:
            rows.append(row)
            frozen[key] = row
    return rows


def write_packs(out, packs, rows, check_manifest):
    manifest = (json.dumps({"schema": 1, "packs": rows}, indent=2) + "\n").encode()
    parse_manifest(manifest)
    if check_manifest:
        frozen = check_manifest.read_bytes()
        if frozen != manifest:
            raise SystemExit("冻结清单与构建结果不一致\n" + manifest_diff(frozen, manifest))
    out.mkdir(parents=True, exist_ok=True)
    for name, raw, row in packs:
        path = out / name
        if not path.is_file() or path.read_bytes() != raw:
            path.write_bytes(raw)
        print(f"{name}\t{len(raw)}\t{row['archive_sha256']}")
    (out / "asset_packs.json").write_bytes(manifest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
