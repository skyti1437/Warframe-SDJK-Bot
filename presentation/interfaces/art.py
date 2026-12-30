"""可复用的宿主图元。界面包只选图层，不能指定绘制代码或改变数据。"""

from __future__ import annotations

from functools import lru_cache
import hashlib
import math

from PIL import Image, ImageDraw


def tint(c1, c2, alpha):
    a, b = (bytes.fromhex(x[1:]) for x in (c1, c2))
    return "#" + bytes(round(x * (1 - alpha) + alpha * y) for x, y in zip(a, b)).hex()


def diamond(draw, x, y, r, color, *, fill=False):
    v = [(x, y - r), (x + r, y), (x, y + r), (x - r, y)]
    draw.polygon(v, fill=color if fill else None, outline=color, width=2)


def _noise(x, y):
    def h(a, b):
        n = (int(a) * 73856093) ^ (int(b) * 19349663)
        return (((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF) / 4294967296

    a, b = math.floor(x), math.floor(y)
    u = x - a
    v = y - b
    u *= u * (3 - 2 * u)
    v *= v * (3 - 2 * v)
    return ((1 - u) * h(a, b) + u * h(a + 1, b)) * (1 - v) + (
        (1 - u) * h(a, b + 1) + u * h(a + 1, b + 1)
    ) * v


@lru_cache(maxsize=18)
def globe(region):
    earth = region in ("地球", "Earth")
    banded = region in ("木星", "Jupiter", "土星", "Saturn")
    warm = region in ("金星", "Venus", "火星", "Mars")
    offset = hashlib.blake2s(region.encode(), digest_size=1).digest()[0]
    radius = 65
    img = Image.new("RGBA", (2 * radius, 2 * radius))
    pix = img.load()
    for j in range(2 * radius):
        for i in range(2 * radius):
            x = (i + 0.5 - radius) / radius
            y = (j + 0.5 - radius) / radius
            r = x * x + y * y
            if r >= 1:
                continue
            z = math.sqrt(1 - r)
            s = math.atan2(0.974 * x - 0.226 * y, z)
            t = math.asin(0.226 * x + 0.974 * y)
            n = (
                _noise(3 * s + offset, 3 * t) * 0.6
                + _noise(10 * s, 11 * t + offset) * 0.28
                + _noise(21 * s, 23 * t) * 0.12
            )
            m = _noise(s * 32 + t * 3, t * 44)
            light = max(0, -0.60 * x - 0.57 * y + 0.60 * z)
            if earth:
                rgb = (72, 136, 166) if n < 0.456 else (115, 154, 111)
                if n < 0.365:
                    rgb = (33, 89, 149)
                cloud = min(
                    1, max(0, (_noise(s * 5 + n, t * 10 + n * 3) * 0.68 + m * 0.32 - 0.52) * 3.6)
                )
                rgb = [c + cloud * (241 - c) for c in rgb]
            elif banded:
                v = (
                    0.56
                    + 0.18 * math.sin(t * 16)
                    + 0.11 * math.sin(t * 34 + n)
                    + 0.13 * math.sin(t * 71 + 1.8 * n)
                    + 0.06 * m
                )
                rgb = (128 + 127 * v, 72 + 153 * v, 44 + 157 * v)
            elif warm:
                v = n * 0.62 + m * 0.18 + 0.2 * math.sin(t * 16 + 7 * n)
                rgb = (166 + 90 * v, 102 + 126 * v, 64 + 120 * v)
            else:
                rgb = (56 + 95 * n, 92 + 104 * n, 116 + 118 * n)
            shade = 0.11 + 0.95 * light**0.74
            air = (1 - z) ** 2 * (0.18 + light * 0.74)
            pix[i, j] = tuple(
                max(0, min(255, int(c * shade + edge * air + amb)))
                for c, edge, amb in zip(rgb, (110, 190, 225), (4, 10, 19))
            ) + (int(255 * min(1, (1 - r) * radius / 1.6)),)
    return img


def orbit(image, x, y, region, colors):
    cx = x + 118
    cy = y + 86
    layer = Image.new("RGBA", (236, 172))
    d = ImageDraw.Draw(layer)
    rail = tint(colors["base"], colors["accent"], 0.48)
    d.ellipse((45, 13, 191, 159), outline=rail, width=1)
    track = (6, 55, 230, 117)

    def ellipse(start, end):
        d.arc(track, start, end, fill=rail, width=2)

    ellipse(180, 360)
    layer.alpha_composite(globe(region), dest=(53, 21))
    ellipse(0, 180)
    d.ellipse((196, 104, 202, 110), fill=colors["accent"])
    tilted = layer.rotate(15, resample=Image.Resampling.BICUBIC)
    image.paste(tilted, (cx - 118, cy - 86), tilted)
