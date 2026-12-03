"""紫卡单渠道 OCR。首读原图，业务未采信时才用同渠道复读。"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal

from PIL import Image, ImageFilter, ImageOps

from . import loadout_ocr, matching, riven_analysis
from .commands.vision import (
    VisionCommands,
    _ImageRejected,
    _reserve_vision_dispatch,
    _scan_size_ok,
    _vision_thread,
)
from .local_ocr import decode_image_data_url
from .local_riven_ocr import analyze_raw, weapon_identity
from .logging_compat import logger
from .parser import RIVEN_STAT_ZH
from .ui_messages import ui

_REVERSE = {name: sid for sid, name in RIVEN_STAT_ZH.items()}
_JPEG_MAX_BYTES = 450 * 1024
_IMAGE_FORMATS = ("PNG", "JPEG", "WEBP")
_MASTERY = re.compile(
    rf"(?:mastery[ _]rank|mr|{riven_analysis.MASTERY_LABEL})\s*:?\s*(\d+)(.*)", re.I
)
_PROPERTIES = {
    "drain": re.compile(r"(?:drain|capacity|容量|消耗)\s*:?\s*(\d+)", re.I),
    "drain_color": re.compile(r"(?:drain[ _]color|容量颜色|容量顏色)\s*:?\s*(\w+)", re.I),
    "rank": re.compile(r"(?:upgrade[ _]rank|rank|强化等级|強化等級)\s*:?\s*([0-8])", re.I),
    "polarity": re.compile(r"(?:polarity|极性|極性)\s*:?\s*(madurai|vazarin|naramon)", re.I),
}


def _plain_lines(content):
    """保留原文数值和符号，只去除排版与明确声明的坐标列。"""
    content = unicodedata.normalize("NFKC", content).replace("−", "-")
    cleaned = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", content).strip()
    try:
        obj = json.loads(cleaned)
    except ValueError:
        obj = None
    if isinstance(obj, list):
        lines = loadout_ocr.coordinate_text_lines(content)
    else:
        lines = content.splitlines()
    decoded = []
    for text in lines:
        fields = text.strip().split(",", 5)
        if len(fields) == 6 and loadout_ocr.coordinate_aabb(fields[:5]):
            text = fields[5]
        text = text.replace("**", "").replace("`", "").replace("\\%", "%").replace("$", "")
        text = re.sub(r"^\s*(?:-\s+(?![\s\d])|[*•]\s+|#{1,6}\s+|\d+[.)、]\s+)", "", text)
        text = text.strip().strip("|").replace("|", ":").strip()
        suffix = re.fullmatch(
            r"([^:+\-]+?)\s*:\s*([+\-]\s*\d+(?:[.,]\d+)?\s*(?:%|秒|米|倍|x|×)?)\s*", text
        )
        if suffix:
            text = suffix[2] + " " + suffix[1].strip()
        if text and not re.fullmatch(r"[-:|\s]+", text):
            decoded.append(text)
    return decoded, obj


def _property_row(text):
    text = unicodedata.normalize("NFKC", text).strip()
    if riven_analysis.has_upgrade_preview_lines(text):
        return None
    if match := _MASTERY.fullmatch(text):
        suffix = match[2]
        if not re.search(r"[+−-]\s*\d", suffix) and not _resolve(suffix.strip()):
            return "mastery_rank", int(match[1])
    for key, pattern in _PROPERTIES.items():
        if match := pattern.fullmatch(text):
            return key, int(match[1]) if key in {"drain", "rank"} else match[1].casefold()
    return None


def has_upgrade_preview(data):
    """检查当前转录、属性与保留的原始观察，避免复读覆盖箭头证据。"""
    if not isinstance(data, dict):
        return False
    has_preview = riven_analysis.has_upgrade_preview_lines
    if any(
        has_preview(data.get(key)) for key in ("lines", "stat_lines", "drain", "capacity", "rank")
    ):
        return True
    for side in ("positive", "negative"):
        if has_preview(data.get(side)):
            return True
        if any(
            has_preview(name) or has_preview(value)
            for name, value in VisionCommands._iter_stat_pairs(data.get(side), side)
        ):
            return True
    local = data.get("_local_ocr") or {}
    verification = local.get("local_verification") or {}
    diagnostics = (local.get("trace") or {}).get("diagnostics") or {}
    raw = local.get("raw") or {}
    decoded = data.get("_line_decode") or {}
    recognition = data.get("_recognition") or {}
    recheck = recognition.get("line_recheck") or {}
    return (
        bool(diagnostics.get("upgrade_preview_ids") or verification.get("upgrade_preview_ids"))
        or any(
            has_preview([row.get("text") for row in source.get("rows", ())])
            for source in (raw, verification.get("raw") or {}, decoded)
        )
        or has_upgrade_preview(recheck.get("original_line_read"))
        or has_upgrade_preview(recheck.get("recheck"))
    )


def _card_properties(structured, lines=()):
    fields = {}
    for line in lines:
        if found := _property_row(line):
            key, value = found
            fields.setdefault(key, set()).add(value)
    properties = {key: next(iter(values)) for key, values in fields.items() if len(values) == 1}
    for key, limit in (("drain", 23), ("mastery_rank", 40), ("rank", 8)):
        value = structured.get(key, properties.get(key))
        if type(value) is int and 0 <= value <= limit:
            properties[key] = value
        else:
            properties.pop(key, None)
    for key, values in (
        (
            "drain_color",
            ("red", "green", "white", "unknown", "红", "绿", "白", "未知", "红色", "绿色", "白色"),
        ),
        ("polarity", ("madurai", "vazarin", "naramon")),
    ):
        value = str(structured.get(key, properties.get(key)) or "").strip().casefold()
        if value in values:
            properties[key] = value
        else:
            properties.pop(key, None)
    return properties


def geometry_properties(result):
    """在本地确认的卡区内读取明确标注的属性，裸数字仍保留原观察。"""
    structured = result.get("structured") or {}
    candidate = result.get("candidate") or {}
    region = candidate.get("region")
    lines = []
    if region and len(region) == 4:
        left, top, right, bottom = region
        for row in (result.get("raw") or {}).get("rows", ()):
            quad = row.get("quad")
            if not quad or not isinstance(row.get("text"), str):
                continue
            xs, ys = zip(*quad)
            if left <= sum(xs) / len(xs) <= right and top <= sum(ys) / len(ys) <= bottom:
                lines.append(row["text"])
    return _card_properties(structured, lines)


def _resolve(name):
    return VisionCommands._stat_id_from_name(name, _REVERSE)


def _decode_lines(lines):
    return riven_analysis.decode_riven_lines(
        lines, lambda name: VisionCommands._stat_id_exact(name, _REVERSE), resolve=_resolve
    )


def observed_weapon_name(title, lookup=None):
    """精确原名优先，只剥离格式明确的卡片词缀。"""
    if not isinstance(title, str) or not title:
        return ""
    title = unicodedata.normalize("NFKC", title).strip(" ·?？")
    if lookup and lookup(title):
        return title
    match = re.search(r"\s+([A-Za-z]+(?:\s*-\s*[A-Za-z]+)+)$", title)
    if not match:
        match = re.search(r"(?<=[\u3400-\u9fff])([A-Z][a-z]{2,}\s*-\s*[a-z]{3,})$", title)
    if match:
        suffix = re.sub(r"\s+", "", match[1])
        if loadout_ocr._RIVEN_SUFFIX_RE.fullmatch(
            suffix
        ) and not matching.is_riven_title_variant_suffix(suffix):
            title = title[: match.start()]
    elif name := matching.riven_card_name(title, matching.riven_tc_ids):
        # 官繁卡面的无连字符词缀也只剥一次，且前段须完整命中官繁词表。
        title = name
    return title if lookup is None or lookup(title) else ""


def needs_title_confirmation(title):
    """未命中目录的混合文字保留为身份疑点。"""
    name = observed_weapon_name(title)
    if any(name.startswith(category + " ") for category in riven_analysis.RIVEN_CATEGORY_LABELS):
        return False
    return matching.is_riven_title_variant_suffix(name) or bool(
        re.search(r"[\u3400-\u9fff]", name) and re.search(r"[A-Za-z]", name)
    )


def _title_identity(title, catalog):
    def lookup(name):
        local_ids = weapon_identity.name_matches(name, catalog) if catalog.get("available") else ()
        return tuple(local_ids) or matching.riven_tc_ids(name)

    name = observed_weapon_name(title, lookup)
    return name, lookup(name) if name else ()


def _is_title(line, catalog):
    if _property_row(line):
        return False
    if riven_analysis._is_riven_title(line, _resolve) or _title_identity(line, catalog)[1]:
        return True
    words = line.split()
    return bool(
        len(words) > 1
        and re.fullmatch(r"[A-Za-z][\w .·'()-]*", line)
        and (
            loadout_ocr._RIVEN_SUFFIX_RE.fullmatch(words[-1])
            or matching.is_riven_title_variant_suffix(line)
        )
    )


def _join_title_rows(rows, catalog):
    """合并可由目录确认的相邻标题片段，保留单独成立的其它标题。"""
    joined = []
    for row in rows:
        joined.append(row)
        for start in range(max(0, len(joined) - 3), len(joined) - 1):
            combined = re.sub(r"-\s+", "-", " ".join(joined[start:]))
            name, ids = _title_identity(combined, catalog)
            if ids and (name == combined or not _is_title(joined[start], catalog)):
                joined[start:] = [combined]
                break
    return joined


@dataclass
class Observation:
    data: dict | None = None
    multiple: bool = False
    accepted: Fields | None = None
    upgrade_preview: bool = False
    incomplete_frame: bool = False


@dataclass
class Fields:
    """业务层通过了武器、数值和完整性校验的字段。"""

    positive: list
    negative: list
    hidden: int
    weapon: str = ""

    def signature(self):
        return _fields(self.positive, self.negative)


def _fields(positive, negative):
    return Counter(
        (sid, side, abs(Decimal(str(value))))
        for side, pairs in (("positive", positive), ("negative", negative))
        for sid, value in pairs
    )


def decode_text(content):
    lines, obj = _plain_lines(content)
    if riven_analysis.has_upgrade_preview_lines(lines) or has_upgrade_preview(obj):
        return Observation(upgrade_preview=True)
    if not lines:
        return Observation()
    catalog = weapon_identity.load_catalog()
    incomplete_frame = False
    if (
        isinstance(obj, dict)
        and isinstance(obj.get("weapon"), str)
        and isinstance(obj.get("stat_lines"), list)
    ):
        title = " ".join(re.sub(r"-\s*\n\s*", "-", obj["weapon"]).split())
        body = obj["stat_lines"]
        properties = _card_properties(obj, (line for line in body if isinstance(line, str)))
        if any(_is_title(line, catalog) for line in body if isinstance(line, str)):
            return Observation(multiple=True)
    else:
        rows = [r["text"] for r in _decode_lines(lines)["rows"] if not r.get("structural")]
        rows = _join_title_rows(rows, catalog)
        titles = [i for i, line in enumerate(rows) if _is_title(line, catalog)]
        if len(titles) != 1:
            return Observation(multiple=len(titles) > 1)
        start = titles[0]
        for stop in range(start + 1, len(rows)):
            footer = _property_row(rows[stop])
            if footer and footer[0] == "mastery_rank":
                break
        else:
            stop = len(rows)
            incomplete_frame = True
        title, body = rows[start], rows[start + 1 : stop]
        while body and re.fullmatch(r"[A-Za-z\s-]+", body[0]):
            title += " " + body.pop(0)
        # 标题与段位已界定卡面。残缺正文也要保留，供复读核对条数。
        body = _decode_lines(riven_analysis.merge_polarity_lines(body))["lines"]
        properties = _card_properties({}, lines)
    if not title or not all(isinstance(v, str) and v.strip() for v in body):
        return Observation()
    _, ids = _title_identity(title, catalog)
    if not ids and needs_title_confirmation(title):
        incomplete_frame = True
    lines = []
    after_mastery = False
    for line in body:
        if prop := _property_row(line):
            after_mastery |= prop[0] == "mastery_rank"
        elif riven_analysis.FOOTER_LABEL.match(line.strip()):
            continue
        elif not (after_mastery and riven_analysis.FOOTER_COMPANION.fullmatch(line.strip())):
            lines.append(line)
            after_mastery = False
    return Observation(
        {
            "weapon": title,
            **({"weapon_id": ids[0]} if len(ids) == 1 else {}),
            "lines": lines,
            **properties,
            "_line_decode": {"rows": [{"text": title}]},
            "_recognition": {"source": "single_ocr"},
        },
        incomplete_frame=incomplete_frame,
    )


def _geometry(content, size):
    width, height = size
    rows = []
    _, obj = _plain_lines(content)
    metadata = {}
    if isinstance(obj, dict) and isinstance(obj.get("rows"), list):
        metadata = _card_properties(obj)
        content = json.dumps(obj["rows"], ensure_ascii=False)
    for line in loadout_ocr.coordinate_text_lines(content):
        if not line.strip() or line.strip().startswith("```"):
            continue
        fields = line.strip().split(",", 5)
        rect = loadout_ocr.coordinate_aabb(fields[:5]) if len(fields) == 6 else None
        if not rect or not fields[5].strip():
            return Observation()
        x, y, h, w, _ = rect
        left, right = (x - w / 2) * width / 1000, (x + w / 2) * width / 1000
        top, bottom = (y - h / 2) * height / 1000, (y + h / 2) * height / 1000
        rows.append(
            {
                "id": len(rows),
                "text": fields[5].strip(),
                "score": None,
                "quad": [[left, top], [right, top], [right, bottom], [left, bottom]],
            }
        )
    if riven_analysis.has_upgrade_preview_lines(
        [row["text"] for row in rows]
    ) or has_upgrade_preview(obj):
        return Observation(upgrade_preview=True)
    result = analyze_raw({"width": width, "height": height, "orientation": 1, "rows": rows})
    candidate = result.get("candidate") or {}
    diagnostics = candidate.get("diagnostics") or {}
    if diagnostics.get("upgrade_preview_ids"):
        return Observation(upgrade_preview=True)
    if "ambiguous_regions" in candidate.get("reason", ()):
        return Observation(multiple=True)
    if len(diagnostics.get("candidate_regions", ())) > 1:
        catalog = weapon_identity.load_catalog()
        text_rows = _join_title_rows([row["text"] for row in rows], catalog)
        if sum(_is_title(line, catalog) for line in text_rows) > 1:
            return Observation(multiple=True)
    if result.get("recognition_state") != "accepted":
        return Observation()
    structured = result["structured"]
    return Observation(
        {
            "weapon": structured["weapon"],
            "weapon_id": structured.get("weapon_id"),
            "lines": structured["lines"],
            **geometry_properties(result),
            **metadata,
            "_recognition": {"source": "single_ocr_geometry"},
        }
    )


def _same_title(first, second):
    def title(obs):
        data = obs.data or {}
        if weapon_id := data.get("weapon_id"):
            return "id", matching.normalize(weapon_id)
        raw = unicodedata.normalize("NFKC", data.get("weapon", "")).strip()
        if not raw:
            return None
        name, ids = _title_identity(raw, weapon_identity.load_catalog())
        if len(ids) == 1:
            return "id", matching.normalize(ids[0])
        return "title", matching.normalize(name or raw)

    a, b = title(first), title(second)
    return bool(a and a == b)


def _one_field(line):
    line = riven_analysis._trailing_to_leading(line) or line
    base, annotation, valid = riven_analysis.split_stat_annotation(line)
    if not valid or len(riven_analysis._NUM_RE.findall(base)) != 1:
        return Counter()
    polarity = riven_analysis._POL_RE.match(base)
    body = polarity[2] if polarity else base
    number = riven_analysis._MULT_RE.search(body) or riven_analysis._NUM_RE.search(body)
    suffix = re.sub(r"^\s*(?:[%米秒°]|(?:ms|m|s)\b)\s*", "", body[number.end() :], flags=re.I)
    name = (body[: number.start()] + " " + suffix).strip(" ·、:：")
    sid = VisionCommands._stat_id_exact(name, _REVERSE)
    if not sid or (annotation and sid != annotation):
        return Counter()
    # 整名已核对，再用业务解析处理极性反转、乘数与数值精度。
    pos, neg, notes = riven_analysis.parse_riven_lines([line], lambda _: sid)
    return _fields(pos, neg) if len(pos) + len(neg) == 1 and not notes else Counter()


def _observed(obs):
    fields = Counter()
    other = []
    for line in (obs.data or {}).get("lines", []):
        line = unicodedata.normalize("NFKC", line).strip()
        if riven_analysis.hidden_line_count([line]):
            continue
        found = _one_field(line)
        if not found:
            prefix = re.fullmatch(r"([^\s+\-−±×x])\s*([+\-−]\s*\d.*)", line)
            if prefix:
                found = _one_field(prefix[2])
        if not found and (number := riven_analysis._NUM_RE.match(line)):
            # 只记录看得见的数值和词条，极性留给通过业务校验的完整读图。
            unsigned = _one_field("+" + line)
            if unsigned:
                ((sid, _, magnitude),) = unsigned
                if magnitude == Decimal(number[0].replace(",", ".")):
                    found[sid, None, magnitude] = 1
        if found:
            fields.update(found)
        else:
            other.append(line)
    return fields, other


def _hidden(obs):
    return riven_analysis.hidden_line_count((obs.data or {}).get("lines", []))


def _confirms(source, candidate, *, allow_partial=False):
    if not candidate.accepted or not _same_title(source, candidate):
        return False
    fields, unparsed = _observed(source)
    count = fields.total()
    if count < 2 or len({sid for sid, _, _ in fields}) != count:
        return False
    if _hidden(source) != candidate.accepted.hidden:
        return False
    target = Counter(
        (sid, None if (sid, None, value) in fields else side, value)
        for sid, side, value in candidate.accepted.signature().elements()
    )
    if not allow_partial:
        return fields == target and not unparsed
    # 两路完整复读一致时，首读的词条必须逐项吻合。漏行时不容许任何残片，
    # 只有四条全对时可忽略一行孤立整数；带符号、小数、单位或名称的行仍需拒收。
    if unparsed:
        return (
            count == 4
            and fields == target
            and len(unparsed) == 1
            and re.fullmatch(r"[0-9]+", unparsed[0]) is not None
        )
    return fields <= target


def _select(primary, enhanced, geometry):
    if not geometry.accepted:
        return None
    target = geometry.accepted.signature()
    if len({sid for sid, _, _ in target}) != target.total():
        return None
    if enhanced.accepted:
        if (
            enhanced.accepted.signature() != target
            or enhanced.accepted.hidden != geometry.accepted.hidden
            or not _same_title(enhanced, geometry)
            or (primary.data and not _confirms(primary, geometry, allow_partial=True))
        ):
            return None
        return enhanced
    # 增强图未通过业务校验时，仍须由原图完整确认坐标结果。
    if not _confirms(primary, geometry):
        return None
    fields, unparsed = _observed(enhanced)
    if (
        not unparsed
        and not (fields - target)
        and (
            not enhanced.data
            or (_same_title(enhanced, geometry) and _hidden(enhanced) <= geometry.accepted.hidden)
        )
    ):
        return geometry
    return None


def _resize(image, scale):
    if scale == 1:
        return image
    size = tuple(max(1, round(n * scale)) for n in image.size)
    if image.has_transparency_data and image.mode not in {"RGBA", "LA"}:
        image = image.convert("RGBA")
    elif image.mode in {"1", "P"}:
        image = image.convert("RGB")
    return image.resize(size, Image.Resampling.LANCZOS)


def _encode_jpeg(
    image: Image.Image, *, max_bytes: int = _JPEG_MAX_BYTES
) -> tuple[str, tuple[int, int]]:
    while True:
        for quality in (90, 82, 75):
            with io.BytesIO() as buf:
                image.save(buf, format="JPEG", quality=quality, optimize=True)
                data = buf.getvalue()
            if len(data) <= max_bytes:
                encoded = base64.b64encode(data).decode("ascii")
                return "data:image/jpeg;base64," + encoded, image.size
        reduced = _resize(image, min(0.8, (max_bytes / len(data)) ** 0.5))
        if reduced.size == image.size:
            raise ValueError("无法在 JPEG 大小上限内编码图片")
        image = reduced


def _orient(image):
    """方向元数据损坏时用已解码的像素，并在重编码时丢弃损坏数据。"""
    if not _scan_size_ok(*image.size, VisionCommands.MAX_SCAN_PIXELS):
        raise _ImageRejected("pixels")
    image.load()
    try:
        exif = image.getexif()
        if exif.get(274, 1) != 1:
            ImageOps.exif_transpose(image, in_place=True)
            return True
        return "exif" in image.info and not exif
    except (OSError, SyntaxError, TypeError, ValueError, OverflowError):
        return True


def _opaque_rgb(image):
    if not image.has_transparency_data:
        return image.convert("RGB")
    rgba = image.convert("RGBA")
    rgb = Image.new("RGB", image.size, (32, 32, 32))
    rgb.paste(rgba, mask=rgba.getchannel("A"))
    return rgb


def _prepare_original(url):
    """保留首读图的色彩，按尺寸、体积和方向决定是否重编码。"""
    raw = decode_image_data_url(url)
    with Image.open(io.BytesIO(raw), formats=_IMAGE_FORMATS) as image:
        needs_reencoding = _orient(image)
        longest = max(image.size)
        mime = url.partition(";")[0].lower().removeprefix("data:")
        if (
            not needs_reencoding
            and image.mode in {"RGB", "L"}
            and not image.has_transparency_data
            and 700 <= longest <= 1800
            and len(raw) <= _JPEG_MAX_BYTES
            and mime == Image.MIME[image.format]
        ):
            return url
        scale = 1.0
        if longest < 700:
            scale = min(3.0, 1200 / longest)
        elif longest > 1800:
            scale = 1800 / longest
        rgb = _opaque_rgb(_resize(image, scale))
        encoded, _ = _encode_jpeg(rgb)
        return encoded


def _enhance(url):
    raw = decode_image_data_url(url)
    with Image.open(io.BytesIO(raw), formats=_IMAGE_FORMATS) as image:
        _orient(image)
        image = _resize(image, min(3.0, 1800 / max(image.size)))
        if image.has_transparency_data:
            image = _opaque_rgb(image)
        gray = ImageOps.autocontrast(ImageOps.grayscale(image), cutoff=0.2)
        gray = gray.filter(ImageFilter.UnsharpMask(radius=1.1, percent=135, threshold=2))
        return _encode_jpeg(gray)


async def transcribe(provider, image_url, prompt):
    """复用已配置的兼容客户端。构造图像消息以免宿主自动添入占位词。"""
    parts = [{"type": "image_url", "image_url": {"url": image_url}}]
    if prompt:
        parts.append({"type": "text", "text": prompt})
    client = provider.client.with_options(max_retries=0)
    create = client.chat.completions.create
    if not callable(create):
        raise ValueError("视觉渠道不可用")
    request = {
        "model": provider.get_model(),
        "messages": [{"role": "user", "content": parts}],
        "temperature": 0,
        "max_tokens": 2048,
        "stream": True,
    }
    _reserve_vision_dispatch(provider)
    stream = await create(**request)
    chunks, finish = [], None
    async with stream:
        async for packet in stream:
            for choice in packet.choices:
                if choice.index == 0:
                    if choice.delta.content:
                        chunks.append(choice.delta.content)
                    if choice.finish_reason:
                        finish = choice.finish_reason
    return "".join(chunks) if finish == "stop" else ""


REASON_MESSAGES = {
    "provider_unavailable": "riven.ocr.provider_unavailable",
    "read_failed": "riven.ocr.read_failed",
    "upgrade_preview": "riven.ocr.upgrade_preview",
    "multiple_cards": "riven.ocr.multiple_cards",
    "unconfirmed": "riven.ocr.unconfirmed",
}


def reason_message(reason):
    return ui(REASON_MESSAGES[reason])


async def read(provider, image_url, validate, geometry_prompt):
    """每次校验走真实业务规则；整份采纳，争议结果不估价。"""
    if provider is None:
        return None, "provider_unavailable"
    observations = []
    for view in ("original", "enhanced", "geometry"):
        try:
            if view == "enhanced":
                enhanced_url, size = await _vision_thread(_enhance, image_url)
            url = (
                await _vision_thread(_prepare_original, image_url)
                if view == "original"
                else enhanced_url
            )
            prompt = geometry_prompt if view == "geometry" else ""
            text = await asyncio.wait_for(transcribe(provider, url, prompt), timeout=60)
            obs = (
                (await _vision_thread(_geometry, text, size))
                if view == "geometry" and text
                else (await _vision_thread(decode_text, text))
            )
            if obs.upgrade_preview:
                return None, "upgrade_preview"
            if obs.multiple:
                return None, "multiple_cards"
            if obs.data and not obs.incomplete_frame:
                validated = await validate(obs.data)
                if isinstance(validated, Fields):
                    obs.accepted = validated
            observations.append(obs)
            primary = observations[0]
            if primary.accepted:
                chosen = primary
            elif view == "enhanced" and _confirms(primary, obs):
                chosen = obs
            elif view == "geometry":
                chosen = _select(*observations)
            else:
                chosen = None
            if chosen:
                chosen.data["_recognition"].update(
                    views=len(observations),
                    selected_view=("original", "enhanced", "geometry")[observations.index(chosen)],
                )
                return chosen.data, ""
        except Exception as exc:
            logger.warning("[sdjk] 紫卡单模型 OCR %s 失败：%s", view, type(exc).__name__)
            return None, "read_failed"
    return (
        None,
        "unconfirmed",
    )
