"""公开提交和分发附件预检。所有输出均省略命中原文，不执行或解包到成员指定的路径。"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import tempfile
from urllib.parse import unquote_to_bytes
import zipfile
import zlib

# 安装包以外还要检查语言包和多平台运行库。每份附件独立限制展开量。
MAX_BYTES = 256 * 1024 * 1024
MAX_MEMBERS = 4096
MAX_DEPTH = 5
RULES = Path(__file__).resolve().parents[1] / ".gitleaks.toml"
_LOCAL = re.compile(
    rb"(?i:[a-z]:[/\\]{1,2}(?:users|home)[/\\]{1,2}|/(?:home|root)/)"
    rb"[^/\\\x00-\x20<>\"'\x60()[\]{}:;]+"
    rb"|/(?:Users|Volumes)/[^/\\\x00-\x20<>\"'\x60()[\]{}:;]+"
    rb"|/(?:private/)?var/folders/[a-zA-Z0-9_-]+/"
)
_KEY = re.compile(
    rb"-----BEGIN (?:OPENSSH |RSA |EC |DSA |ENCRYPTED )?PRIVATE KEY-----"
    rb"|(?:github_pat_|gh[pousr]_|glpat-)[A-Za-z0-9_-]{20,}"
)


class UnsafeMaterial(ValueError):
    """只允许传固定类别，不拼入来自文件、归档或异常的文本。"""


def check_bytes(data: bytes) -> None:
    """检查可读字符串，包含带 NUL 的可执行文件及宽字符路径。"""
    if b"\0" in data:
        data = data.replace(b"\0", b"")
    if b"%" in data and re.search(rb"%(?:2[fF]|5[cC]|3[aA]|25)", data):
        for _ in range(2):
            data = unquote_to_bytes(data)
    lowered = data.lower()
    if any(
        part in lowered
        for part in (b"/users", b"/home", b"/root/", b"/volumes/", b"/var/folders/", b":\\")
    ) and _LOCAL.search(data):
        raise UnsafeMaterial("含本机用户目录或临时路径")
    if _KEY.search(data):
        raise UnsafeMaterial("含私钥或访问令牌特征")


def check_file(name: str, data: bytes, *, on_content=None, on_metadata=None) -> None:
    """核验实际发布字节，包括归档元数据和嵌套成员。可将检查过的明文交给额外扫描器。"""
    remaining, entries = MAX_BYTES, MAX_MEMBERS

    def metadata(value: bytes) -> None:
        if value:
            check_bytes(value)
            if on_metadata is not None:
                on_metadata(value)

    def inspect(label: str, raw: bytes, depth: int) -> None:
        nonlocal remaining, entries
        if depth == 0:
            metadata(label.encode("utf-8"))
        if depth > MAX_DEPTH or len(raw) > MAX_BYTES:
            raise UnsafeMaterial("附件过大或嵌套过深")
        ext = PurePosixPath(label).suffix.lower()
        if ext in {".tar", ".tgz", ".xz", ".bz2", ".7z", ".rar", ".zst"}:
            raise UnsafeMaterial("不支持的归档类型，请单独展开复核")
        if ext == ".zip" or raw.startswith((b"PK\x03\x04", b"PK\x05\x06")):
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                metadata(archive.comment)
                seen = set()
                for item in archive.infolist():
                    entries -= 1
                    if entries < 0 or item.file_size > remaining:
                        raise UnsafeMaterial("归档超出成员数或展开体积限制")
                    key = item.orig_filename
                    metadata(key.encode("utf-8"))
                    metadata(item.comment)
                    metadata(item.extra)
                    if (
                        key != item.filename
                        or "\\" in key
                        or ":" in key
                        or key.casefold() in seen
                        or any(
                            part in ("", ".", "..", ".git")
                            for part in key.removesuffix("/").split("/")
                        )
                        or stat.S_ISLNK(item.external_attr >> 16)
                        or item.flag_bits & 1
                    ):
                        raise UnsafeMaterial("归档含不安全、重名或加密成员")
                    seen.add(key.casefold())
                    if item.is_dir():
                        if item.file_size:
                            raise UnsafeMaterial("归档目录包含数据")
                        continue
                    remaining -= item.file_size
                    inspect(key, archive.read(item), depth + 1)
        elif ext == ".gz" or raw.startswith(b"\x1f\x8b\x08"):
            check_bytes(raw[:4096])
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
                inner = stream.read(remaining + 1)
            remaining -= len(inner)
            if remaining < 0:
                raise UnsafeMaterial("压缩文件超出展开体积限制")
            inspect(label[:-3] if ext == ".gz" else label, inner, depth + 1)
        else:
            check_bytes(raw)
            if on_content is not None:
                on_content(raw)

    try:
        inspect(name, data, 0)
    except UnsafeMaterial:
        raise
    except (ValueError, OSError, RuntimeError, EOFError, zipfile.BadZipFile, zlib.error):
        raise UnsafeMaterial("无法完整检查归档") from None


def commit_messages(base: str | None):
    """读取将要公开的每条提交正文，包括标题、合并提交及尾注。"""
    if base is None:
        selection = ["-1", "HEAD"]
    elif base == "0" * 40:
        selection = ["HEAD"]
    elif re.fullmatch(r"[0-9a-f]{40}", base):
        selection = [base + "..HEAD"]
    else:
        raise UnsafeMaterial("提交基线无效")
    output = subprocess.check_output(
        ["git", "log", "-z", "--no-show-signature", "--format=%B", *selection, "--"],
        stderr=subprocess.PIPE,
    )
    if output:
        yield from output.removesuffix(b"\0").split(b"\0")


def scan_attachments(paths, *, scanner: str | None = None, messages=()) -> int:
    """可选的外部扫描器只读取随机临时目录中的编号文件。"""
    count = 0
    with tempfile.TemporaryDirectory() as temp:

        def record(raw):
            nonlocal count
            count += 1
            if scanner:
                (Path(temp) / f"entry-{count}.txt").write_bytes(raw)

        for message in messages:
            check_bytes(message)
            record(message)
        for index, path in enumerate(paths):
            if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
                raise UnsafeMaterial("附件不是常规文件或超过检查上限")
            metadata = []
            check_file(path.name, path.read_bytes(), on_content=record, on_metadata=metadata.append)
            if scanner and metadata:
                (Path(temp) / f"metadata-{index}.txt").write_bytes(
                    b"\n".join(metadata).replace(b"\0", b"")
                )
        if scanner and any(Path(temp).iterdir()):
            result = subprocess.run(
                [
                    scanner,
                    "dir",
                    "--config",
                    str(RULES),
                    "--exit-code",
                    "9",
                    "--no-banner",
                    "--redact=100",
                    "--ignore-gitleaks-allow",
                    "--max-decode-depth",
                    "2",
                    temp,
                ],
                capture_output=True,
                timeout=300,
            )
            if result.returncode == 9:
                raise UnsafeMaterial("扫描规则命中，内容未回显")
            if result.returncode:
                raise UnsafeMaterial("扫描器执行失败，请核对工具和规则文件")
    return count


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path, help="待发布的附件、清单或提交说明文件")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--base", help="检查自该完整提交 SHA 至 HEAD 的全部提交说明")
    group.add_argument("--github-event", action="store_true", help="按当前 GitHub 事件检查提交范围")
    parser.add_argument("--gitleaks", action="store_true", help="再用 Gitleaks 检查展开后的内容")
    args = parser.parse_args()
    if not (args.files or args.base or args.github_event):
        parser.error("请指定待核验的文件或提交范围")
    try:
        base = args.base
        if args.github_event:
            event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
            kind = os.environ["GITHUB_EVENT_NAME"]
            if kind == "pull_request":
                base = event["pull_request"]["base"]["sha"]
            elif kind == "push":
                base = event["before"]
            elif kind != "workflow_dispatch":
                raise UnsafeMaterial("无法确定提交范围")
        messages = commit_messages(base) if args.github_event or args.base else ()
        count = scan_attachments(
            args.files, scanner="gitleaks" if args.gitleaks else None, messages=messages
        )
    except UnsafeMaterial as exc:
        print(f"公开预检未通过，{exc}", file=sys.stderr)
        return 1
    except (OSError, KeyError, ValueError, subprocess.SubprocessError):
        print("公开预检未完成，请检查附件、提交范围和扫描工具。", file=sys.stderr)
        return 1
    print(f"公开预检通过，共核验 {count} 项。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
