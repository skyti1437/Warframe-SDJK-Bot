"""根据 PyPI 版本元数据复核或更新两个 ARM 平台的 OCR wheel。"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

import httpx
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name, parse_wheel_filename
from packaging.version import Version

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.local_ocr_install import (  # noqa: E402
    MAX_ASSET_BYTES,
    PLATFORMS,
    PURE_WHEEL,
    WHEEL_COUNT,
    frozen_wheel_tags,
    platform_assets,
)

MANIFEST_PATH = "core/data/local_ocr_assets.json"
MANIFEST = ROOT / MANIFEST_PATH
ARM_PLATFORMS = ("darwin-arm64", "linux-arm64")


def metadata_source(pin):
    return f"https://pypi.org/pypi/{pin['name']}/{pin['version']}/json"


def validate_file(entry):
    filename = entry["filename"]
    name, version, _, tags = parse_wheel_filename(filename)
    url = urlsplit(entry["url"])
    if (
        name != canonicalize_name(entry["name"])
        or version != Version(entry["version"])
        or (url.scheme, url.netloc) != ("https", "files.pythonhosted.org")
        or url.path.split("/")[-1] != filename
        or url.query
        or url.fragment
        or type(entry["bytes"]) is not int
        or not 0 < entry["bytes"] <= MAX_ASSET_BYTES
        or not re.fullmatch(r"[a-f0-9]{64}", entry["sha256"])
        or entry["metadata_source"] != metadata_source(entry)
    ):
        raise ValueError(f"冻结文件名、来源、版本、字节数或摘要无效：{filename}")
    return tags


def select_wheel(pin, release, key):
    """通用包复用原文件，原生包只接受最低系统版本能安装的最高优先级候选。"""
    identity = f"{pin['name']}=={pin['version']}"
    pure = PURE_WHEEL in validate_file(pin)
    if release is None:
        if pure:
            return pin
        raise ValueError(f"{key} 快照缺少 {identity}")
    source = metadata_source(pin)
    if release.get("source", source) != source:
        raise ValueError(f"{identity} 快照来源不符")
    requires = release.get("requires_python") or release.get("info", {}).get("requires_python")
    priority = {tag: i for i, tag in enumerate(frozen_wheel_tags(key)) if tag != PURE_WHEEL}
    candidates = {}
    for row in release["urls"]:
        if row["packagetype"] != "bdist_wheel" or row["yanked"] is not False:
            continue
        filename = row["filename"]
        name, version, _, tags = parse_wheel_filename(filename)
        if name != canonicalize_name(pin["name"]) or version != Version(pin["version"]):
            continue
        if pure:
            if filename != pin["filename"]:
                continue
            rank = 0
        else:
            ranks = [priority[tag] for tag in tags if tag in priority]
            if not ranks:
                continue
            rank = min(ranks)
        if any(
            spec and "3.12.0" not in SpecifierSet(spec)
            for spec in (requires, row.get("requires_python"))
        ):
            continue
        entry = {
            "name": pin["name"],
            "version": pin["version"],
            "filename": filename,
            "sha256": row["sha256"] if "sha256" in row else row["digests"]["sha256"],
            "bytes": row["size"],
            "url": row["url"],
            "metadata_source": source,
        }
        validate_file(entry)
        candidates.setdefault(rank, []).append(entry)
    best = candidates[min(candidates)] if candidates else []
    if len(best) != 1:
        raise ValueError(f"{key} {identity} 需要唯一首选 wheel，实际找到 {len(best)} 个")
    if pure and best[0] != pin:
        raise ValueError(f"{identity} 通用文件与顶层冻结记录不一致")
    return best[0]


def check_frozen_wheels(manifest, client):
    """按正式清单的精确文件名查 PyPI，逐平台比对 URL、字节数和 SHA-256。"""
    releases = {}
    expected_pins = None
    problems = []
    checked = 0
    for key in PLATFORMS:
        entries = platform_assets(manifest, key)["dependencies"]
        pins = {(canonicalize_name(e["name"]), Version(e["version"])) for e in entries}
        if len(entries) != WHEEL_COUNT or len(pins) != WHEEL_COUNT:
            raise ValueError(f"{key} 应冻结 {WHEEL_COUNT} 个不同的依赖")
        if expected_pins is None:
            expected_pins = pins
        elif pins != expected_pins:
            raise ValueError(f"{key} 依赖及版本与顶层清单不一致")
        allowed_tags = set(frozen_wheel_tags(key))
        for entry in entries:
            filename = entry["filename"]
            if not allowed_tags.intersection(validate_file(entry)):
                raise ValueError(f"{key} wheel 标签不匹配：{filename}")
            source = metadata_source(entry)
            if source not in releases:
                response = client.get(source)
                response.raise_for_status()
                releases[source] = response.json()["urls"]
            matches = [row for row in releases[source] if row["filename"] == filename]
            if len(matches) != 1:
                problems.append(f"{key} {filename}：PyPI 精确文件匹配数 {len(matches)}")
                continue
            row = matches[0]
            if row["packagetype"] != "bdist_wheel" or row["yanked"] is not False:
                problems.append(f"{key} {filename}：PyPI 文件类型不符或已撤回")
                continue
            for field, actual in (
                ("bytes", row["size"]),
                ("sha256", row["digests"]["sha256"]),
                ("url", row["url"]),
            ):
                if entry[field] != actual:
                    problems.append(f"{key} {filename}：{field} 清单 {entry[field]}，PyPI {actual}")
            checked += 1
    if problems:
        raise ValueError("\n".join(problems))
    return checked


def verify_release_wheels(data):
    """核对待分发的清单字节。上游不可用时让发布预检失败。"""
    try:
        with httpx.Client(timeout=15) as client:
            return check_frozen_wheels(json.loads(data), client)
    except (AttributeError, KeyError, TypeError, httpx.HTTPError) as exc:
        raise ValueError(f"无法完成 OCR wheel 的 PyPI 对拍：{exc}") from exc


def verify_download(client, entry):
    digest = hashlib.sha256()
    size = 0
    with client.stream("GET", entry["url"]) as response:
        response.raise_for_status()
        for chunk in response.iter_bytes(1024 * 1024):
            size += len(chunk)
            if size > entry["bytes"]:
                raise ValueError(f"{entry['filename']} 下载字节数超过冻结值")
            digest.update(chunk)
    if size != entry["bytes"] or digest.hexdigest() != entry["sha256"]:
        raise ValueError(f"{entry['filename']} 下载字节数或 SHA-256 与冻结值不符")


def lock(manifest, platforms, snapshot, client, verify):
    pins = manifest["dependencies"]
    if len(pins) != WHEEL_COUNT or len({canonicalize_name(p["name"]) for p in pins}) != WHEEL_COUNT:
        raise ValueError("顶层清单应包含 25 个不同的固定版本依赖")
    if sum(PURE_WHEEL in validate_file(p) for p in pins) != 16:
        raise ValueError("顶层清单应包含 16 个通用 wheel 与 9 个原生 wheel")

    releases = []
    for pin in pins:
        identity = f"{pin['name']}=={pin['version']}"
        if snapshot is None:
            response = client.get(metadata_source(pin))
            response.raise_for_status()
            release = response.json()
        else:
            release = snapshot.get(identity)
        releases.append((pin, release))

    overlays = {}
    verified = set()
    for key in platforms:
        wheels = [select_wheel(pin, release, key) for pin, release in releases]
        system, machine = PLATFORMS[key]
        overlays[key] = {
            "platform": {"system": system, "machine": machine, "python": "3.12"},
            "dependencies": wheels,
        }
        if verify:
            for entry in wheels:
                artifact = (entry["url"], entry["bytes"], entry["sha256"])
                if artifact not in verified:
                    verify_download(client, entry)
                    verified.add(artifact)
    return overlays


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--platform", choices=(*ARM_PLATFORMS, "all"), default="all")
    parser.add_argument(
        "--metadata-file", type=Path, help="读取 PyPI 快照，省略时查询官方版本 JSON API"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--update", action="store_true", help="全部验证成功后写回所选平台")
    mode.add_argument("--check", action="store_true", help="将所选平台与冻结清单逐项对拍（默认）")
    parser.add_argument(
        "--verify-download", action="store_true", help="下载选中的 wheel 并复算字节数和 SHA-256"
    )
    args = parser.parse_args(argv)
    platforms = ARM_PLATFORMS if args.platform == "all" else (args.platform,)
    try:
        manifest = json.loads(MANIFEST.read_bytes())
        snapshot = json.loads(args.metadata_file.read_bytes()) if args.metadata_file else None
        if args.metadata_file and not isinstance(snapshot, dict):
            raise ValueError("快照顶层必须是按包名和版本索引的对象")
        with httpx.Client(timeout=60) as client:
            overlays = lock(manifest, platforms, snapshot, client, args.verify_download)
        current = manifest["additional_platforms"]
        changed = [key for key in platforms if current.get(key) != overlays[key]]
        if changed and not args.update:
            raise ValueError("冻结清单与所选 wheel 不一致：" + "、".join(changed))
        if changed:
            current.update(overlays)
            with NamedTemporaryFile(dir=MANIFEST.parent, delete=False) as tmp:
                temporary = Path(tmp.name)
            try:
                temporary.write_bytes(
                    json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
                )
                temporary.chmod(MANIFEST.stat().st_mode)
                temporary.replace(MANIFEST)
            finally:
                temporary.unlink(missing_ok=True)
    except (OSError, ValueError, KeyError, TypeError, httpx.HTTPError) as exc:
        parser.exit(1, f"锁定失败：{exc}\n")
    for key in platforms:
        result = "已更新" if key in changed else "一致"
        print(f"{key}  {len(overlays[key]['dependencies'])} 个 wheel，清单{result}")
    if args.verify_download:
        print("所有选定 wheel 的下载字节数和 SHA-256 均已独立复核")
    return 0


if __name__ == "__main__":
    sys.exit(main())
