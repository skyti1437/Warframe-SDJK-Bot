"""Phase 0B-1 的离线夹具和交付对拍入口。"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import random
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import uuid
import zipfile
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core import asset_packs, wiki_intro  # noqa: E402
from core.parser import COMMAND_ALIASES  # noqa: E402

PACKS = ("fonts-sc-enhanced", "wiki-intro")
PRODUCTION_PACK_RELEASES = {
    "fonts-sc-enhanced": ("assets-v1.0.0", "fonts-sc-enhanced-1.0.0.zip"),
    "wiki-intro": ("assets-v1.2.1", "wiki-intro-1.0.1.zip"),
    "locale-tc": ("assets-v1.2.1", "locale-tc-1.1.1.zip"),
    "fonts-tc": ("assets-v1.1.0", "fonts-tc-1.0.0.zip"),
}
DATA = ROOT / "core/data"
FIXTURE = ROOT / "tests/fixtures/wiki_pack_cases.json"
MIGRATIONS = {
    f"core/data/{name}": f"kb_src/asset-packs/wiki-intro/{name}"
    for name in ("wiki_intro.json", "wiki_intro_en.json")
}
ADDITIONS = {
    "scripts/build_asset_packs.py",
    "scripts/font_tier1_3500.txt",
    "tests/asset_pack_cases.py",
    "tests/fixtures/wiki_pack_cases.json",
}
DELETIONS = set(MIGRATIONS) | {
    "core/data/relic_inverse.json",
    "core/data/fonts/NotoSansCJKsc-Subset-Bold.otf",
}
MODIFICATIONS = set(
    """
.github/workflows/ci.yml
README.md README.en.md _conf_schema.json main.py
core/asset_packs.py core/render.py core/wiki_intro.py core/drops.py core/data_registry.py
core/commands/wiki_misc.py core/commands/relic.py core/webpanel.py pages/sdjk/index.html
core/data/asset_packs.json core/data/drops.json core/data/fonts/OFL.txt
core/data/fonts/NotoSansCJKsc-Subset-Regular.otf
scripts/build_font_subset.py scripts/font_subset_charset.txt scripts/build_drops.py
scripts/kb/build_relic_index.py scripts/dev_relic_preview.py scripts/build_wiki_intro.py
scripts/build_wiki_intro_en.py scripts/make_market_zip.py dist/package_release.py
dist/OPENSOURCE_README.md dist/SDJKwfbot_README.md
tests/test_asset_packs.py tests/test_data_registry.py tests/test_render_overflow.py
tests/test_render_parse.py tests/test_webpanel.py tests/test_card_locale_audit.py
tests/test_wiki_intro.py tests/test_kb_quality.py tests/test_search_and_paging.py
tests/test_translation_locale.py tests/test_valence_autorefresh.py tests/test_relic_list.py
tests/test_sync_guard.py
""".split()
)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def json_out(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


@contextmanager
def offline():
    def forbidden(*args, **kwargs):
        raise AssertionError("离线验收禁止 DNS 和网络连接")

    with (
        patch.object(socket, "getaddrinfo", forbidden),
        patch.object(socket, "create_connection", forbidden),
        patch.object(socket.socket, "connect", forbidden),
        patch.object(socket.socket, "connect_ex", forbidden),
    ):
        yield


@contextmanager
def deterministic_ids():
    from core import messaging, store

    rng = random.Random(20261126)
    with (
        patch.object(
            store, "uuid", SimpleNamespace(uuid4=lambda: uuid.UUID(int=rng.getrandbits(128)))
        ),
        patch.object(
            messaging, "secrets", SimpleNamespace(token_hex=lambda n: rng.randbytes(n).hex())
        ),
    ):
        yield rng


async def import_pack(manager, directory, pack_id):
    descriptor = manager._descriptor(pack_id)
    name = descriptor.download_urls[0].rsplit("/", 1)[-1]

    async def stream():
        with (directory / name).open("rb") as source:
            while block := source.read(asset_packs.BLOCK):
                yield block

    return await manager.import_local_archive(pack_id, stream())


def fixture_payloads():
    if directory := os.environ.get("SDJK_AUDIT_PACKS"):

        async def imported():
            with tempfile.TemporaryDirectory(prefix="sdjk-wiki-test-") as root:
                manager = asset_packs.AssetPackManager(Path(root))
                await import_pack(manager, Path(directory), wiki_intro.PACK_ID)
                view = await asyncio.to_thread(wiki_intro.load_view, manager)
                assert view and tuple(map(len, view.table)) == (13046, 36430, 1414)
                with manager.open_pack_snapshot(wiki_intro.PACK_ID) as snapshot:
                    payloads = tuple(
                        snapshot.read_bytes(name)
                        for name in (
                            "wiki_intro.json",
                            "wiki_intro_en.json",
                        )
                    )
                await manager.close()
                return payloads

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(imported())
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=1) as worker:
            return worker.submit(lambda: asyncio.run(imported())).result()
    fixture = json.loads(FIXTURE.read_bytes())
    zh = json.dumps(fixture["zh"], ensure_ascii=False).encode()
    en = fixture["en"]
    en["source_sha256"] = {"wiki_intro.json": digest(zh)}
    return zh, json.dumps(en, ensure_ascii=False).encode()


@contextmanager
def fixture_view(data=None):
    if data is None:
        view = wiki_intro.decode_view(*fixture_payloads())
    else:
        view = wiki_intro.WikiView(wiki_intro.parse_table(data), {})
    with wiki_intro.use_view(view):
        yield view


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args])


def baseline(args):
    directory = args.artifacts.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="base-", dir=directory.parent) as temporary:
        tree = Path(temporary)
        archive = git(ROOT, "archive", args.commit)
        subprocess.run(["tar", "-xf", "-", "-C", str(tree)], input=archive, check=True)
        runner = (
            "import runpy, sys; "
            "sys.path.insert(0, 'tests'); "
            "from asset_pack_cases import deterministic_ids, offline; "
            "sys.argv[0] = 'tests/test_card_locale_audit.py'; "
            "net = offline(); net.__enter__(); ids = deterministic_ids(); ids.__enter__(); "
            "runpy.run_path(sys.argv[0], run_name='__main__')"
        )
        # 从候选测试辅助文件取网络护栏，巡检和所有插件代码来自基线归档。
        shutil.copyfile(__file__, tree / "tests/asset_pack_cases.py")
        with (directory / "run.log").open("w") as log:
            subprocess.run(
                [
                    sys.executable,
                    "-c",
                    runner,
                    "--all",
                    "--locales",
                    "zh,en",
                    "--require-shipped-fonts",
                    "--artifacts",
                    str(directory),
                ],
                cwd=tree,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
            )


def compare_routes(args):
    fields = ("title", "lines", "footer", "text", "markdown", "buttons")
    reports = [json.loads((p / "report.json").read_text()) for p in (args.baseline, args.a, args.b)]

    def keyed(report):
        return {
            (item["route"], item["lang"], item["case"]): {key: item.get(key) for key in fields}
            for item in report["cases"]
            if item["route"] in COMMAND_ALIASES and item["route"] != "wiki"
        }

    reference, a, b = map(keyed, reports)
    diff = []
    for label, rows in (("A", a), ("B", b)):
        for key in sorted(rows.keys() | reference.keys()):
            if rows.get(key) != reference.get(key):
                diff.append(
                    {
                        "state": label,
                        "key": key,
                        "base": reference.get(key),
                        "actual": rows.get(key),
                    }
                )
    summaries = [report["summary"] for report in reports]
    route_count = len({key[0] for key in reference if key[2] == "main"})
    json_out(
        args.out,
        {
            "routes": route_count,
            "cases": len(reference),
            "summaries": summaries,
            "differences": diff,
        },
    )
    assert route_count == args.expect_non_wiki and not diff
    assert all(
        row["baseline"] == {"zh": 59, "en": 59} and not row["failures"] and not row["skips"]
        for row in summaries
    )


def _archive(path, *, strict=False, expected_commit=None):
    files, ledger = {}, []
    with zipfile.ZipFile(path) as archive:
        prefix = ""
        if strict:
            commit = archive.comment.decode("ascii")
            assert re.fullmatch(r"[0-9a-f]{40}", commit), (path, commit)
            assert expected_commit is None or commit == expected_commit, (path, commit)
            prefix = f"Warframe-SDJK-Bot-{commit}/"
        for info in archive.infolist():
            if strict:
                assert info.filename.startswith(prefix), (path, info.filename, prefix)
                relative = info.filename.removeprefix(prefix).removesuffix("/")
                assert not relative or (
                    not ({"", ".", ".."} & set(relative.split("/"))) and "\\" not in relative
                ), (path, info.filename)
            if info.is_dir():
                continue
            name = info.filename.removeprefix(prefix) if strict else info.filename.split("/", 1)[1]
            assert name, (path, info.filename)
            assert name not in files
            files[name] = archive.read(info)
            ledger.append((name, info.file_size, info.compress_size))
    top = sorted(ledger, key=lambda row: (-row[2], row[0]))[:20]
    ledger = {"bytes": path.stat().st_size, "sha256": digest(path.read_bytes()), "top20": top}
    if strict:
        ledger.update(commit=commit, prefix=prefix)
    return files, ledger


def verify_delivery(args):
    changes = {}
    raw = git(args.candidate, "diff", "--name-status", "-z", "--no-renames", args.base, "HEAD")
    entries = raw.decode().strip("\0").split("\0")
    for status, path in zip(entries[::2], entries[1::2], strict=True):
        changes.setdefault(status, set()).add(path)
    assert changes.get("A") == ADDITIONS | set(MIGRATIONS.values()), changes
    assert changes.get("D") == DELETIONS and changes.get("M", set()) <= MODIFICATIONS, changes
    for tree in (args.candidate, args.public):
        assert not git(tree, "status", "--porcelain")
    for old, new in MIGRATIONS.items():
        assert (
            git(args.candidate, "show", f"{args.base}:{old}") == (args.candidate / new).read_bytes()
        )

    stage = set(git(args.public, "ls-tree", "-r", "--name-only", "HEAD").decode().splitlines())
    assert len(stage) == 365 and not (DELETIONS & stage)
    assert not any(name.startswith("kb_src/") for name in stage)
    private, p_ledger = _archive(args.private_zip)
    public, q_ledger = _archive(args.public_zip)
    assert private == public and len(private) == 167
    assert p_ledger["bytes"] <= 9500000 and q_ledger["bytes"] <= 9500000
    assert {
        "core/data/wiki_effect_zh.json",
        "core/data/drops.json",
        "core/data/relic_index.json",
        "core/data/asset_packs.json",
        "core/data/fonts/NotoSansCJKsc-Subset-Regular.otf",
        "core/data/fonts/OFL.txt",
    } <= private.keys()
    assert not (DELETIONS & private.keys())
    assert not any(name.startswith(("kb_src/", "scripts/", "tests/")) for name in private)
    for name, raw in private.items():
        assert raw == (args.public / name).read_bytes()
    from core.drops import derive_relic_inverse

    inverse = derive_relic_inverse(json.loads(private["core/data/relic_index.json"]))

    def encode(data):
        return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()

    old_inverse = json.loads(
        git(args.candidate, "show", f"{args.base}:core/data/relic_inverse.json")
    )
    assert encode(inverse) == encode(old_inverse)
    assert (
        digest(encode(inverse))
        == "bc91ca4accccf2bb805b3f01146589321b0dd8ba7cc9b78b07a30058246f7a69"
    )
    assert len(inverse) == 608 and sum(map(len, inverse.values())) == 4796
    drops = private["core/data/drops.json"]
    old_drops = git(args.candidate, "show", f"{args.base}:core/data/drops.json")
    assert encode(json.loads(old_drops)) == drops and len(drops) == 1343859
    assert digest(drops) == "5c46982372d3982cf614beb76c208aa782fa97e8cd530998488b83d990e4f3a8"
    import csv

    with (args.comparisons / "manifest.tsv").open() as stream:
        pictures = list(csv.DictReader(stream, delimiter="\t"))
    assert len({(row["sample"], row["locale"], row["state"]) for row in pictures}) == 64
    assert all(
        digest((args.comparisons / row["png"]).read_bytes()) == row["sha256"] for row in pictures
    )
    assert len(list(args.comparisons.glob("*/*/contact.png"))) == 16
    json_out(
        args.out,
        {
            "candidate": git(args.candidate, "rev-parse", "HEAD").decode().strip(),
            "public": git(args.public, "rev-parse", "HEAD").decode().strip(),
            "stage_files": len(stage),
            "runtime_files": len(private),
            "changes": {key: sorted(paths) for key, paths in changes.items()},
            "private_zip": p_ledger,
            "public_zip": q_ledger,
            "drops_bytes": len(drops),
            "drops_sha256": digest(drops),
            "inverse_sha256": digest(encode(inverse)),
            "comparison_pages": len(pictures),
        },
    )


P0B2_ADDITIONS = {
    "core/game_terms.py",
    "core/ui_messages.py",
    "core/data/legacy_term_ids.json",
    "tests/test_multilang_core.py",
}
P0B2_MODIFICATIONS = set(
    """
main.py core/i18n.py core/asset_packs.py core/parser.py core/store.py core/push.py core/arbi.py
core/api_client.py core/de_worldstate.py core/drops.py core/wiki_intro.py core/formatters.py
core/render.py core/webpanel.py core/data_registry.py core/damage_calc.py core/calculators.py
core/commands/base.py core/commands/daily.py core/commands/market.py core/commands/dun.py
core/commands/arbitration.py core/commands/relic.py core/commands/rotations.py
core/commands/wiki_misc.py core/commands/scan.py pages/sdjk/index.html scripts/kb/build_relic_index.py
tests/test_webpanel.py tests/test_card_locale_audit.py tests/asset_pack_cases.py dist/package_release.py
scripts/make_market_zip.py tests/test_sync_guard.py scripts/font_subset_charset.txt
core/data/fonts/NotoSansCJKsc-Subset-Regular.otf
""".split()
)


def _phase0b2_cases(report):
    summary = report["summary"]
    assert summary["baseline"] == {"zh": 59, "en": 59}, summary
    assert all(summary[key] == 0 for key in ("failures", "skips", "visible_missing")), summary
    cases = {}
    for row in report["cases"]:
        key = (row["route"], row["lang"], row["case"])
        assert key not in cases, key
        assert key[0] in (*COMMAND_ALIASES, "token-colors") and key[1] in {"zh", "en"}, key
        cases[key] = row
    assert {key for key in cases if key[2] == "main"} == {
        (route, lang, "main") for route in COMMAND_ALIASES for lang in ("zh", "en")
    }
    return cases


def _drawn_theme(page):
    calls = page["texts"]
    if not calls:
        return ""
    top = calls[0]["xy"][1]
    return "".join(call["value"] for call in calls if call["xy"][1] == top)


def _phase0b2_assets(report, path, state):
    enhanced = state == "B"
    origin = "enhanced" if enhanced else "subset"
    for row in report["cases"]:
        for page in row["pages"]:
            slots = [page["fonts"][slot] for slot in ("regular", "bold")]
            assert all(slot["origin"] == origin for slot in slots), (path, state, slots)
            assert [slot["weight"] for slot in slots] == ([400, 700] if enhanced else [400, 400])
            assert all(
                slot["version"] == "1.0.0"
                if enhanced
                else slot["file"] == "NotoSansCJKsc-Subset-Regular.otf"
                for slot in slots
            ), (path, slots)
    manifest = json.loads((DATA / "asset_packs.json").read_bytes())
    expected = {row["pack_id"]: row for row in manifest["packs"]}
    for lang in ("zh", "en"):
        receipt = path / f"import-{lang}.json"
        if enhanced:
            rows = json.loads(receipt.read_bytes())
            assert len(rows) == 2 and {row["pack_id"] for row in rows} == set(PACKS), receipt
            for row in rows:
                descriptor = expected[row["pack_id"]]
                assert row["active_version"] == row["version"] == descriptor["version"], receipt
                assert row["archive_sha256"] == descriptor["archive_sha256"], receipt
        else:
            assert not receipt.exists(), (path, state)


def _phase0b2_pngs(row, directory, *, require_digest):
    from PIL import Image

    pages, images = row["pages"], row["images"]
    assert len(pages) == len(images), (directory, row["route"], images)
    for number, (page, name) in enumerate(zip(pages, images, strict=True), 1):
        expected = f"{row['route']}/{row['lang']}/{row['case']}-{number:02}.png"
        assert name == page.get("file") == expected, (directory, expected, name, page.get("file"))
        image = directory / name
        assert image.resolve().is_relative_to(directory.resolve()), image
        raw = image.read_bytes()
        actual_hash = digest(raw)
        if require_digest or "png_sha256" in page:
            assert page.get("png_sha256") == actual_hash, (image, "PNG SHA-256 mismatch")
        with Image.open(BytesIO(raw), formats=["PNG"]) as png:
            yield png.convert("RGBA"), actual_hash


def _phase0b2_pixels(base, new, base_dir, candidate_dir):
    from PIL import ImageChops

    old = list(_phase0b2_pngs(base, base_dir, require_digest=False))
    current = list(_phase0b2_pngs(new, candidate_dir, require_digest=True))
    changes = {}
    for i, ((a, a_hash), (b, b_hash)) in enumerate(zip(old, current)):
        if a_hash == b_hash:
            continue
        bounds = ImageChops.difference(a, b).getbbox(alpha_only=False) if a.size == b.size else None
        if a.size != b.size or bounds:
            changes[f"pixels_{i}"] = {
                "base": {"size": a.size, "sha256": a_hash},
                "candidate": {"size": b.size, "sha256": b_hash},
                "changed_bbox": bounds,
            }
    return changes


def _phase0b2_difference(base, new):
    fields = ("title", "lines", "footer", "text", "markdown", "buttons", "business_records")
    difference = {
        field: [base.get(field), new.get(field)]
        for field in fields
        if base.get(field) != new.get(field)
    }

    def output(row):
        counts = tuple(len(row[field]) for field in ("images", "text", "markdown", "buttons"))
        images, text, markdown, _ = counts
        kind = (
            "image2"
            if images == 2
            else "image+text"
            if images and text
            else ("image" if images else "markdown" if markdown else "text")
        )
        return (
            counts,
            row.get("output_kind") or kind,
            row.get("reply_page_count", max(1, images)),
            len(row["pages"]),
        )

    if (a := output(base)) != (b := output(new)):
        difference["output"] = [a, b]
    for i, (left, right) in enumerate(zip(base["pages"], new["pages"])):
        metadata = new.get("semantics") or []
        a, b = _drawn_theme(left), _drawn_theme(right)
        declared = metadata[i]["theme"] if i < len(metadata) else b
        if a != b or declared != b:
            difference[f"theme_{i}"] = [a, b, declared]
        a, b = ([call["value"] for call in page["texts"]] for page in (left, right))
        if a != b:
            first = next(
                (j for j, (old, current) in enumerate(zip(a, b)) if old != current),
                min(len(a), len(b)),
            )
            difference[f"drawn_{i}"] = {
                "first": first,
                "counts": [len(a), len(b)],
                "base": a[first : first + 8],
                "new": b[first : first + 8],
            }

        def payload(page):
            return [
                (
                    table["cells"],
                    table["header"],
                    table["timer"],
                    [col[2] for col in table["columns"]],
                )
                for table in page["tables"]
            ]

        a, b = payload(left), payload(right)
        if a and a != b:
            difference[f"tables_{i}"] = [a, b]
        if i < len(metadata):
            # 历史审计只记录专用表格。对新增的语义表，核对声明与实际绘制的列角色。
            roles = [tuple(roles) for roles in metadata[i]["tables"]]
            actual = {tuple(columns) for _, _, _, columns in b}
            if roles and any(
                tuple(role for role in row if role != "timer") not in actual for row in roles
            ):
                difference[f"table_roles_{i}"] = [roles, sorted(actual)]
            if i < len(base.get("semantics") or []):
                original = base["semantics"][i]
                if metadata[i] != original:
                    difference[f"semantics_{i}"] = [original, metadata[i]]
    return difference


def compare_phase0b2(args):
    output = {"states": {}, "differences": []}
    for state, base, candidate in (
        ("A", args.base_a, args.candidate_a),
        ("B", args.base_b, args.candidate_b),
    ):
        reports = [json.loads((path / "report.json").read_bytes()) for path in (base, candidate)]
        a, b = map(_phase0b2_cases, reports)
        for report, path in zip(reports, (base, candidate), strict=True):
            _phase0b2_assets(report, path, state)
        output["states"][state] = {
            "base": reports[0]["summary"],
            "candidate": reports[1]["summary"],
            "cases": len(a),
            "pngs": sum(len(row["images"]) for row in b.values()),
        }
        for key in sorted(a.keys() | b.keys()):
            changes = (
                _phase0b2_difference(a[key], b[key])
                if key in a and key in b
                else {"present": [key in a, key in b]}
            )
            if key in a and key in b:
                try:
                    changes.update(_phase0b2_pixels(a[key], b[key], base, candidate))
                except (AssertionError, OSError, ValueError) as exc:
                    changes["png_integrity"] = str(exc)
            if changes:
                output["differences"].append({"state": state, "key": key, "fields": changes})
        wiki = a["wiki", "en", "main"]
        broken_wiki = dict(wiki, lines=[*wiki["lines"], "changed fact"])
        assert "lines" in _phase0b2_difference(wiki, broken_wiki)
        relic = a["relic", "en", "main"]
        import copy

        broken_price = copy.deepcopy(relic)
        for table in broken_price["pages"][0]["tables"]:
            del table["cells"][3]
        assert "tables_0" in _phase0b2_difference(relic, broken_price)
    json_out(args.out, output)
    assert not output["differences"], (
        f"{len(output['differences'])} integrity differences: {args.out}"
    )


def _phase0b2_archives(
    private_zip,
    public_zip,
    projection,
    private_commit,
    public_commit,
    *,
    private_sha256,
    public_sha256=None,
):
    from scripts.make_market_zip import market_files

    assert private_commit != public_commit and not private_zip.samefile(public_zip), (
        "需要两份独立归档"
    )
    private, p_ledger = _archive(private_zip, strict=True, expected_commit=private_commit)
    public, q_ledger = _archive(public_zip, strict=True, expected_commit=public_commit)
    assert p_ledger["sha256"] != q_ledger["sha256"], "需要两份独立归档"
    expected = market_files(projection)
    assert len(expected) == 170
    for path, actual in ((private_zip, private), (public_zip, public)):
        assert actual == expected, (
            path,
            sorted(expected.keys() - actual.keys()),
            sorted(actual.keys() - expected.keys()),
            sorted(
                name for name in expected.keys() & actual.keys() if actual[name] != expected[name]
            ),
        )
    assert p_ledger["sha256"] == private_sha256, (
        f"私有归档整包 SHA-256 不一致：{p_ledger['sha256']}，预期 {private_sha256}"
    )
    if public_sha256 is not None:
        assert q_ledger["sha256"] == public_sha256, (
            f"公开归档整包 SHA-256 不一致：{q_ledger['sha256']}，预期 {public_sha256}"
        )
    return private, public, p_ledger, q_ledger


def verify_phase0b2(args):
    from core.drops import derive_relic_inverse
    from scripts.make_market_zip import make_github_archive

    changes = {}
    raw = git(args.candidate, "diff", "--name-status", "-z", "--no-renames", args.base, "HEAD")
    entries = raw.decode().strip("\0").split("\0")
    for status, path in zip(entries[::2], entries[1::2], strict=True):
        changes.setdefault(status, set()).add(path)
    assert changes.keys() == {"A", "M"} and changes["A"] == P0B2_ADDITIONS, changes
    assert len(changes["M"]) == 34 and changes["M"] <= P0B2_MODIFICATIONS, changes
    for checkout in (args.candidate, args.public):
        assert not git(checkout, "status", "--porcelain")

    sys.path.insert(0, str(args.candidate / "dist"))
    try:
        import sync_opensource as sync
    finally:
        sys.path.pop(0)
    stage = args.candidate / "dist/opensource/astrbot_plugin_warframe_sdjkbot"
    projection = sync.stage_files(stage)
    candidate = sync.candidate_sha(args.candidate)
    ok, gates = sync.local_gates(projection, args.candidate, candidate)
    assert ok, gates
    tree = (
        git(args.public, "ls-tree", "-rz", "--name-only", "HEAD").decode().strip("\0").split("\0")
    )
    assert len(tree) == len(projection) == 369 and set(tree) == projection.keys()
    assert P0B2_ADDITIONS <= projection.keys()
    assert not any(name.startswith("kb_src/") for name in tree)
    for name in tree:
        assert (args.public / name).read_bytes() == projection[name], name

    public_commit = git(args.public, "rev-parse", "HEAD").decode().strip()
    # 私有预检提交由固定元数据及完整公开投影合成。独立重建预期提交，
    # 防止把待验 ZIP 自报的 Git 归档注释当成预期来源。
    with tempfile.TemporaryDirectory(prefix="sdjk-archive-origin-") as tmp:
        expected_zip = Path(tmp) / "expected.zip"
        make_github_archive(projection, expected_zip, candidate=candidate, top=0)
        private_sha256 = digest(expected_zip.read_bytes())
        with zipfile.ZipFile(expected_zip) as rebuilt:
            private_commit = rebuilt.comment.decode("ascii")
    private, _, p_ledger, q_ledger = _phase0b2_archives(
        args.private_zip,
        args.public_zip,
        projection,
        private_commit,
        public_commit,
        private_sha256=private_sha256,
    )
    assert P0B2_ADDITIONS - {"tests/test_multilang_core.py"} <= private.keys()
    assert not any(name.startswith(("kb_src/", "scripts/", "tests/")) for name in private)
    for name, value in private.items():
        assert value == projection[name], name
    for ledger in (p_ledger, q_ledger):
        ledger["entries"] = len(private)
        ledger["margin"] = 9_500_000 - ledger["bytes"]
        ledger["delta_from_phase0b1"] = ledger["bytes"] - 8_465_041
        assert ledger["margin"] >= 0, ledger

    preserved = ("core/data/relic_index.json", "core/data/asset_packs.json")
    for name in preserved:
        assert git(args.candidate, "show", f"{args.base}:{name}") == private[name]
    for name in ("CHANGELOG.md",):
        assert (
            git(args.candidate, "show", f"{args.base}:{name}")
            == (args.candidate / name).read_bytes()
        )
    manifests = json.loads(private["core/data/asset_packs.json"])["packs"]
    assert {row["pack_id"] for row in manifests} == set(PACKS) and len(manifests) == 2
    index = json.loads(private["core/data/relic_index.json"])
    inverse = derive_relic_inverse(index)
    inverse_hash = digest(json.dumps(inverse, ensure_ascii=False, separators=(",", ":")).encode())
    assert (len(index), len(inverse), sum(map(len, inverse.values()))) == (799, 608, 4796)
    assert inverse_hash == "bc91ca4accccf2bb805b3f01146589321b0dd8ba7cc9b78b07a30058246f7a69"
    assert json.loads(private["core/data/legacy_term_ids.json"])["rewards"].keys() == inverse.keys()
    json_out(
        args.out,
        {
            "candidate": candidate,
            "public": git(args.public, "rev-parse", "HEAD").decode().strip(),
            "stage_count": len(tree),
            "runtime_count": len(private),
            "gates": gates,
            "private_zip": p_ledger,
            "public_zip": q_ledger,
            "inverse_sha256": inverse_hash,
            "changes": {status: sorted(names) for status, names in changes.items()},
        },
    )


P1_PUBLIC_ADDITIONS = {"scripts/build_tc_locale.py", "tests/test_tc_locale.py"}
P1_PRIVATE_ADDITIONS = {
    "kb_src/asset-packs/locale-tc/" + path
    for path in (
        "sources.lock.json",
        "pep-513105d5.zip",
        "client-tc-44.1.4.json",
        "client-en-44.1.4.json",
        "bindings.json",
        "ui.reviewed.json",
        "panel.reviewed.json",
        "commands.reviewed.json",
    )
}
P1_MODIFICATIONS = set(
    """
main.py _conf_schema.json core/api_client.py core/asset_packs.py core/game_terms.py
core/commands/wiki_misc.py core/commands/scan.py
core/i18n.py core/parser.py core/render.py core/ui_messages.py core/webpanel.py
core/data/asset_packs.json pages/sdjk/index.html scripts/build_asset_packs.py
scripts/build_font_subset.py scripts/make_market_zip.py dist/package_release.py
.github/workflows/ci.yml tests/asset_pack_cases.py tests/test_asset_packs.py
tests/test_multilang_core.py tests/test_webpanel.py tests/test_render_overflow.py
tests/test_sync_guard.py tests/test_card_locale_audit.py tests/test_data_registry.py
""".split()
)


def _phase1_projection(checkout):
    sys.path.insert(0, str(checkout / "dist"))
    try:
        import package_release as release
        import sync_opensource as sync
    finally:
        sys.path.pop(0)
    stage = checkout / "dist/opensource/astrbot_plugin_warframe_sdjkbot"
    projection = sync.stage_files(stage)
    candidate = sync.candidate_sha(checkout)
    ok, gates = sync.local_gates(projection, checkout, candidate)
    assert ok, gates
    assert len(projection) == 371
    assert P1_PUBLIC_ADDITIONS <= projection.keys() and not P1_PRIVATE_ADDITIONS & projection.keys()
    assert not release.scan_sensitive(stage)
    return candidate, projection, gates


def prepare_phase1_public(args):
    from scripts.make_market_zip import _git

    _, projection, _ = _phase1_projection(args.candidate)
    destination = args.public.resolve()
    assert not destination.is_relative_to(args.candidate.resolve())
    destination.mkdir()
    _git(destination, "init", "--quiet")
    for name, data in sorted(projection.items()):
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    _git(destination, "add", "--force", "--all")
    _git(
        destination,
        "-c",
        "user.name=SDJK Audit",
        "-c",
        "user.email=audit@example.invalid",
        "-c",
        "commit.gpgSign=false",
        "commit",
        "--quiet",
        "-m",
        "生成 Phase 1 公开验收提交",
    )
    assert not git(destination, "status", "--porcelain")


def verify_phase1(args):
    from scripts.make_market_zip import _git, make_github_archive

    candidate, projection, gates = _phase1_projection(args.candidate)
    git(args.candidate, "merge-base", "--is-ancestor", args.base, candidate)
    changes = {}
    raw = git(args.candidate, "diff", "--name-status", "-z", "--no-renames", args.base, candidate)
    entries = raw.decode().strip("\0").split("\0")
    for status, name in zip(entries[::2], entries[1::2], strict=True):
        changes.setdefault(status, set()).add(name)
    assert changes.keys() == {"A", "M"} and changes["M"] <= P1_MODIFICATIONS, changes
    assert changes["A"] == P1_PUBLIC_ADDITIONS | P1_PRIVATE_ADDITIONS, changes
    assert not git(args.public, "status", "--porcelain")
    public_commit = git(args.public, "rev-parse", "HEAD").decode().strip()
    public_names = git(args.public, "ls-tree", "-rz", "--name-only", public_commit).decode()
    assert set(public_names.rstrip("\0").split("\0")) == projection.keys()
    for name, data in projection.items():
        assert (args.public / name).read_bytes() == data, name
    public_sha = digest(
        _git(
            args.public,
            "archive",
            "--format=zip",
            f"--prefix=Warframe-SDJK-Bot-{public_commit}/",
            public_commit,
        )
    )

    with tempfile.TemporaryDirectory(prefix="sdjk-phase1-origin-") as tmp:
        expected = Path(tmp) / "expected.zip"
        make_github_archive(projection, expected, candidate=candidate, top=0)
        private_sha = digest(expected.read_bytes())
        with zipfile.ZipFile(expected) as archive:
            private_commit = archive.comment.decode("ascii")
    private, _, p_ledger, q_ledger = _phase0b2_archives(
        args.private_zip,
        args.public_zip,
        projection,
        private_commit,
        public_commit,
        private_sha256=private_sha,
        public_sha256=public_sha,
    )
    manifest_path = "core/data/asset_packs.json"
    current = asset_packs.parse_manifest(private[manifest_path])
    old = asset_packs.parse_manifest(git(args.candidate, "show", f"{args.base}:{manifest_path}"))
    assert len(current) == 4 and all(current[key] == desc for key, desc in old.items())
    new = [current[(pack, "1.0.0")] for pack in ("locale-tc", "fonts-tc")]
    for desc, kind, count in zip(new, ("locale", "font"), (5, 4), strict=True):
        assert desc.kind == kind and len(desc.files) == count
        assert desc.download_urls == (
            f"{asset_packs.OFFICIAL_BASE}/assets-v1.1.0/{desc.pack_id}-1.0.0.zip",
        )
        assert not set(desc.files) & {
            Path(name).name for name in private if not name.endswith("/OFL.txt")
        }
    assert private["CHANGELOG.md"] == git(args.candidate, "show", f"{args.base}:CHANGELOG.md")
    assert json.loads(private["_conf_schema.json"])["default_language"]["options"] == ["cn", "en"]
    assert b"version: v1.3.6" in private["metadata.yaml"]
    for ledger in (p_ledger, q_ledger):
        ledger["entries"] = len(private)
        ledger["margin"] = 9_500_000 - ledger["bytes"]
        assert ledger["margin"] >= 0, ledger
    json_out(
        args.out,
        {
            "candidate": candidate,
            "public": public_commit,
            "stage_count": len(projection),
            "runtime_count": len(private),
            "gates": gates,
            "private_zip": p_ledger,
            "public_zip": q_ledger,
            "changes": {status: sorted(names) for status, names in changes.items()},
        },
    )


P1B_BASE = "050a312fd0e62ac83b87407883c7da169e147f02"
P1B_MODIFICATIONS = set(
    """
.github/workflows/ci.yml main.py
core/api_client.py core/game_terms.py core/i18n.py core/parser.py core/render.py
core/ui_messages.py core/formatters.py core/data/asset_packs.json
core/commands/base.py core/commands/market.py core/commands/riven.py core/commands/wiki_misc.py
kb_src/asset-packs/locale-tc/bindings.json kb_src/asset-packs/locale-tc/ui.reviewed.json
kb_src/asset-packs/locale-tc/commands.reviewed.json scripts/build_tc_locale.py
tests/asset_pack_cases.py tests/test_card_locale_audit.py tests/test_tc_locale.py
tests/test_multilang_core.py
core/arbi.py core/baro.py core/calculators.py core/de_worldstate.py core/display_time.py
core/drops.py core/matching.py core/messaging.py core/push.py core/search.py
core/store.py core/tents.py core/wiki_intro.py core/webpanel.py core/request_queue.py
core/commands/arbitration.py core/commands/daily.py core/commands/dun.py
core/commands/progress.py core/commands/relic.py core/commands/rotations.py
tests/test_display_language.py tests/test_translation_locale.py tests/test_help_coverage.py
tests/test_help_table.py tests/test_parser.py tests/test_parser_boundary.py tests/test_dun.py
tests/test_dun_push.py tests/test_push.py tests/test_wm_part.py tests/test_wm_prime_suffix.py
tests/test_relic_list.py tests/test_wiki_intro.py tests/test_bounty_card.py
tests/test_rotation_batches.py tests/test_message_output.py tests/test_webpanel.py
core/damage_calc.py core/damage_engine.py core/loadout_ocr.py core/portable_riven.py
core/riven_analysis.py core/riven_ocr_reader.py core/riven_pools.py
core/riven_rating.py core/riven_sale.py
core/commands/scan.py core/commands/vision.py
tests/test_scan_damage.py tests/test_external_only_hints.py tests/test_riven_rating.py
tests/test_render_parse.py tests/test_render_semantic_colors.py tests/test_render_overflow.py
""".split()
)


def _phase1b_privacy(checkout, trees):
    instructions = git(checkout, "show", "17f762c:AGENTS.md")
    line = next(
        row
        for row in instructions.splitlines()
        if b"dist/opensource/astrbot_plugin_warframe_sdjkbot/" in row and b'grep -rEn "' in row
    )
    known = line.split(b'"')[1].split(b"|")
    assert known and all(word.isdigit() for word in known), "私有 ID 清单格式"
    ledger = {}
    for name, files in trees.items():
        hits = [
            location
            for location, raw in files.items()
            if any(word in raw or word in location.encode() for word in known)
        ]
        assert not hits, f"{name}: 私有 ID 命中 {len(hits)} 个路径"
        samples = {}
        for location, raw in files.items():
            if Path(location).suffix.lower() in {".py", ".json", ".md"}:
                found = [
                    number
                    for number, row in enumerate(raw.splitlines(), 1)
                    if re.search(rb"(?<![0-9])[0-9]{10,11}(?![0-9])", row)
                ]
                if found:
                    samples[location] = found
        ledger[name] = {
            "known_ids_checked": len(known),
            "known_id_matches": 0,
            "files_scanned": len(files),
            "numeric_candidates_by_line": samples,
        }
    return ledger


def verify_phase1b(args):
    from scripts.make_market_zip import _git, make_github_archive

    assert args.base == P1B_BASE, "Phase 1B-1 基线不匹配"
    candidate, projection, gates = _phase1_projection(args.candidate)
    git(args.candidate, "merge-base", "--is-ancestor", args.base, candidate)
    git(args.candidate, "diff", "--check", args.base, candidate)
    raw = git(args.candidate, "diff", "--name-status", "-z", "--no-renames", args.base, candidate)
    entries = raw.decode().rstrip("\0").split("\0")
    changes = dict((name, status) for status, name in zip(entries[::2], entries[1::2], strict=True))
    assert set(changes.values()) == {"M"} and changes.keys() <= P1B_MODIFICATIONS, changes
    assert not git(args.public, "status", "--porcelain")
    public_commit = git(args.public, "rev-parse", "HEAD").decode().strip()
    public_names = git(args.public, "ls-tree", "-rz", "--name-only", public_commit).decode()
    assert set(public_names.rstrip("\0").split("\0")) == projection.keys()
    for name, data in projection.items():
        assert (args.public / name).read_bytes() == data, name
    public_sha = digest(
        _git(
            args.public,
            "archive",
            "--format=zip",
            f"--prefix=Warframe-SDJK-Bot-{public_commit}/",
            public_commit,
        )
    )
    with tempfile.TemporaryDirectory(prefix="sdjk-phase1b-archive-") as tmp:
        expected = Path(tmp) / "expected.zip"
        make_github_archive(projection, expected, candidate=candidate, top=0)
        private_sha = digest(expected.read_bytes())
        with zipfile.ZipFile(expected) as archive:
            private_commit = archive.comment.decode("ascii")
    private, public, private_ledger, public_ledger = _phase0b2_archives(
        args.private_zip,
        args.public_zip,
        projection,
        private_commit,
        public_commit,
        private_sha256=private_sha,
        public_sha256=public_sha,
    )
    manifest = "core/data/asset_packs.json"
    old_bytes = git(args.candidate, "show", f"{args.base}:{manifest}")
    previous = json.loads(old_bytes)
    current = json.loads(private[manifest])
    old_assets = asset_packs.parse_manifest(old_bytes)
    new_assets = asset_packs.parse_manifest(private[manifest])
    assert len(old_assets) == 4 and old_assets.keys() == new_assets.keys()
    assert previous.keys() == current.keys() and previous["schema"] == current["schema"]
    pack_checks = {}
    for old_desc, new_desc in zip(previous["packs"], current["packs"], strict=True):
        pack = old_desc["pack_id"]
        assert new_desc["pack_id"] == pack and old_desc.keys() == new_desc.keys()
        if pack == "locale-tc":
            for key in old_desc.keys() - {
                "archive_sha256",
                "archive_max_bytes",
                "extracted_max_bytes",
                "files",
            }:
                assert old_desc[key] == new_desc[key], (pack, key)
            old_files = {item["path"]: item["sha256"] for item in old_desc["files"]}
            new_files = {item["path"]: item["sha256"] for item in new_desc["files"]}
            assert old_files.keys() == new_files.keys()
            for member in {"locale.json", "panel.json"}:
                assert old_files[member] == new_files[member], member
        else:
            assert old_desc == new_desc, pack
        pack_id = (pack, new_desc["version"])
        desc = new_assets[pack_id]
        raw_zip = (args.packs / f"{pack}-{desc.version}.zip").read_bytes()
        assert len(raw_zip) == desc.archive_max_bytes and digest(raw_zip) == desc.archive_sha256, (
            pack
        )
        pack_checks[pack] = {
            "bytes": len(raw_zip),
            "sha256": desc.archive_sha256,
            "baseline_sha256": old_assets[pack_id].archive_sha256,
        }
    assert b"version: v1.3.6" in private["metadata.yaml"]
    for ledger in (private_ledger, public_ledger):
        ledger["entries"] = len(private)
        ledger["margin"] = 9_500_000 - ledger["bytes"]
        assert ledger["margin"] >= 0, ledger
    privacy = _phase1b_privacy(
        args.candidate,
        {"projection": projection, "private_zip": private, "public_zip": public},
    )
    json_out(
        args.out,
        {
            "base": args.base,
            "candidate": candidate,
            "public": public_commit,
            "stage_count": len(projection),
            "runtime_count": len(private),
            "gates": gates,
            "private_zip": private_ledger,
            "public_zip": public_ledger,
            "packs": pack_checks,
            "changes": dict(sorted(changes.items())),
            "privacy": privacy,
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(required=True)
    for func, names in (
        (baseline, ("artifacts",)),
        (compare_routes, ("baseline", "a", "b", "out")),
        (compare_phase0b2, ("base-a", "candidate-a", "base-b", "candidate-b", "out")),
        (prepare_phase1_public, ("candidate", "public")),
        (verify_phase1, ("candidate", "public", "private-zip", "public-zip", "out")),
        (verify_phase1b, ("candidate", "public", "private-zip", "public-zip", "out")),
        (verify_phase0b2, ("candidate", "public", "private-zip", "public-zip", "out")),
        (
            verify_delivery,
            ("candidate", "public", "private-zip", "public-zip", "comparisons", "out"),
        ),
    ):
        sub = subs.add_parser(func.__name__.replace("_", "-"))
        sub.set_defaults(func=func)
        for name in names:
            sub.add_argument(f"--{name}", type=Path, required=True)
        if func is baseline:
            sub.add_argument("--commit", required=True)
            sub.add_argument("--offline", action="store_true", required=True)
        if func is compare_routes:
            sub.add_argument("--expect-non-wiki", type=int, required=True)
        if func in (verify_delivery, verify_phase0b2, verify_phase1, verify_phase1b):
            sub.add_argument("--base", required=True)
        if func is verify_phase1b:
            packs = os.environ.get("SDJK_AUDIT_PACKS")
            sub.add_argument("--packs", type=Path, default=packs, required=not packs)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
