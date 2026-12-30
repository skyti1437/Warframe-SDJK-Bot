"""Lossless output for both renderers. Load Pillow only when writing a card."""

from __future__ import annotations

import struct
import zlib
from contextlib import closing
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PIL import Image


def _png_bands(image: "Image.Image"):
    width, height = image.size
    stride = 3 * width
    rows = max(1, min(256, (1 << 20) // max(1, stride)))
    for y in range(0, height, rows):
        with closing(image.crop((0, y, width, min(y + rows, height)))) as band:
            raw = memoryview(band.tobytes())
        scanlines = (raw[i : i + stride] for i in range(0, len(raw), stride))
        yield b"\0".join((b"", *scanlines))


def save(image: "Image.Image", path: Path, *, custom_background: bool = False) -> None:
    """扁平不透明 RGB 卡片的无损极速 PNG 编码（filter 0）；含自定义底图或非 RGB 回退 Pillow。"""
    from PIL import PngImagePlugin

    chunk = getattr(PngImagePlugin, "putchunk", None)
    target = path.open("xb")
    try:
        with target:
            if custom_background or image.mode != "RGB" or image.info or chunk is None:
                image.save(target, "PNG", optimize=False, compress_level=1)
                return
            stream = zlib.compressobj(level=1, memLevel=7)
            header = struct.pack(">IIBBBBB", *image.size, 8, 2, 0, 0, 0)
            target.write(b"\x89PNG\r\n\x1a\n")
            chunk(target, b"IHDR", header)
            for data in _png_bands(image):
                if block := stream.compress(data):
                    chunk(target, b"IDAT", block)
            chunk(target, b"IDAT", stream.flush())
            chunk(target, b"IEND")
    except Exception:
        path.unlink(missing_ok=True)
        raise
