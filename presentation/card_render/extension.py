"""Local, deterministic lower-edge palette and a single continuous field of contour lines."""

from __future__ import annotations

import math
from statistics import median

from PIL import Image, ImageDraw


def _mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b, strict=True))


def _median(pixels):
    return tuple(round(median(channel)) for channel in zip(*pixels, strict=True))


def palette(image):
    """Sample the last opaque rows, not the file's transparent padding or single-pixel highlights."""
    with image.resize((55, 54), Image.Resampling.BOX) as small, small.convert("RGBA") as rgba:
        pix = rgba.load()
        buckets = [[] for _ in range(5)]
        taken = 0
        for y in range(53, -1, -1):
            strip = [(x, pix[x, y][:3]) for x in range(55) if pix[x, y][3] >= 80]
            if len(strip) < 5:
                continue
            for x, color in strip:
                buckets[x // 11].append(color)
            taken += 1
            if taken == 7:
                break
    total = [c for band in buckets for c in band]
    if not total:
        return ()
    base = _median(total)
    return tuple(_mix(base, _median(band), 0.83) if band else base for band in buckets)


def _lum(rgb):
    return rgb[0] * 0.213 + rgb[1] * 0.715 + rgb[2] * 0.072


def _restrained(rgb, light):
    # Preserve hue, avoid an almost white background beneath pale foreground text.
    if light:
        return _mix(rgb, (246, 246, 246), min(0.83, max(0.23, (184 - _lum(rgb)) / 180)))
    exposure = min(1.0, 102 / max(1, _lum(rgb)))
    return tuple(min(255, round(c * exposure)) for c in rgb)


def _smooth(x):
    v = max(0, min(1, x))
    return v * v * (3 - 2 * v)


def extend(canvas, start, feather, swatches, dim, mode):
    if not swatches or mode not in ("contour", "tint"):
        return
    width, height = canvas.size
    length = height - start
    if length < 2 or dim >= 1:
        return
    light = _lum(canvas.getpixel((0, height - 1))) > 138
    colours = [_restrained(c, light) for c in swatches]
    average = tuple(round(sum(c) / len(c)) for c in zip(*colours, strict=True))
    strength = 1 - dim
    # A tiny colour field, interpolated in bands. No photograph or full-size mask
    # is copied down the sheet. Only the underlay below the original is changed.
    rows = max(48, min(720, math.ceil(length / 7)))
    values = []
    for j in range(rows):
        y = min(length - 1, max(0, (j + 0.5) * length / rows - 0.5))
        base = canvas.getpixel((0, start + round(y)))
        # The photograph is composited over this ramp, not added to it.
        # Cancel the double attenuation at the join. For a constant image,
        # the combined opacity stays equal to (1 - dim) through the fade.
        t = _smooth((y + 1) / feather)
        blend = strength * t / (dim + strength * t)
        progress = _smooth((y - feather) / max(1, length - feather))
        amount = blend * (1 - 0.61 * progress)
        for color in colours:
            values.append(_mix(base, _mix(color, average, progress * 0.75), amount))
    with Image.new("RGB", (len(colours), rows)) as ramp:
        ramp.putdata(values)
        for begin in range(0, length, 256):
            end = min(begin + 256, length)
            box = (0, rows * begin / length, len(colours), rows * end / length)
            with ramp.resize((width, end - begin), Image.Resampling.BILINEAR, box=box) as part:
                canvas.paste(part, (0, start + begin))
    if mode != "contour" or length - feather < width * 0.105 or width < 80:
        return
    # A non-repeating sweep on either side. Tints and asymmetry come from the image.
    pen = ImageDraw.Draw(canvas, "RGBA")
    edge = _mix(average, (24, 40, 64) if light else (209, 226, 231), 0.65)
    rise = max(-1, min(1, (_lum(swatches[-1]) - _lum(swatches[0])) / 125))
    start += feather // 2
    length = height - start
    for side in (-1, 1):
        shift = 0.48 if side == 1 else -0.46
        for i in range(9):
            offset = (i - 4) * 0.019
            prev = None
            steps = max(72, math.ceil(length / 13))
            for j in range(steps + 1):
                v = j / steps
                bend = math.sin((v + 0.025 * rise) * 4.82 + shift)
                secondary = math.cos(7.5 * v + 1.4 * shift)
                distance = (
                    0.04
                    + 0.138 * bend
                    - 0.049 * secondary
                    + offset * (1 + 0.53 * secondary)
                    + 0.02 * side * rise
                )
                point = (
                    round(width * (1 - distance if side > 0 else distance)),
                    start + round(length * v),
                )
                fade = _smooth(v / 0.17) * _smooth((1 - v) / 0.10)
                weight = 1 if i in (2, 6) else 0.49
                alpha = round(74 * strength * fade * weight)
                if prev is not None and alpha:
                    pen.line((prev, point), fill=(*edge, alpha), width=max(1, round(width / 1240)))
                prev = point
