"""从随包原表生成检索行投影。--check 校验来源、行序和所有显示字段。"""

import argparse
import csv
import gzip
import io
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import search  # noqa: E402


def projection() -> bytes:
    hashes = search._source_hashes()
    rows = search._build_rows()
    if search._source_hashes() != hashes:
        raise ValueError("构建期间检索源表发生变化")
    output = io.StringIO(newline="")
    output.write(" ".join((search._INDEX_FORMAT, str(len(rows)), *hashes)) + "\n")
    csv.writer(output, delimiter="\t").writerows(rows)
    return output.getvalue().encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=search._PACKED_INDEX)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = projection()
    if args.check:
        with gzip.open(args.out, "rb") as stream:
            if stream.read() != data:
                raise SystemExit("检索投影与源表不一致")
        print("检索投影与源表一致")
        return
    with NamedTemporaryFile(dir=args.out.parent, delete=False) as output:
        temp = Path(output.name)
    try:
        with (
            temp.open("wb") as raw,
            gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as stream,
        ):
            stream.write(data)
        temp.chmod(0o644)
        temp.replace(args.out)
    finally:
        temp.unlink(missing_ok=True)
    print(f"检索投影已生成（{args.out.stat().st_size} 字节）")


if __name__ == "__main__":
    main()
