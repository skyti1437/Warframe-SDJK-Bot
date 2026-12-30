"""消息分片、收件人筛选和重投边界。"""

from __future__ import annotations

import math

from .. import i18n
from ..formatters import parse_iso
from ..messaging import LiteralProgress
from ..ui_messages import ui


def _bounty_round(cycle) -> tuple[str, float]:
    """保留旧事件键的原始写法，把 ISO、Unix 秒及 oracle 毫秒换算为统一的截止时间。"""
    expiry = cycle.get("expiry") if isinstance(cycle, dict) else None
    key = str(expiry).strip()
    try:
        end = float(key)
    except ValueError:
        dt = parse_iso(key)
        if dt is None:
            raise ValueError("赏金轮换时间缺失或无效") from None
        end = dt.timestamp()
    else:
        if end >= 1e11:
            end /= 1000
    if not math.isfinite(end) or end <= 0:
        raise ValueError("赏金轮换时间缺失或无效")
    return key, end


def _bounty_parts_for(parts: list[dict], sids: set[str]) -> list[dict]:
    return [
        {"text": part["text"], "sids": [sid for sid in part["sids"] if sid in sids]}
        for part in parts
        if sids.intersection(part["sids"])
    ]


def _bounty_parts_text(parts: list[dict], sids: set[str]) -> str:
    mine = [part["text"] for part in parts if sids.intersection(part["sids"])]
    if not mine:
        return ""
    body = "\n".join(f"· {text}" for text in mine)
    if len(mine) == 1:
        return ui("push.bounty", assignment=mine[0])
    return ui("push.bounties", count=len(mine), assignments=body)


def _delivery_sections(sections: list[dict], sids: set[str]) -> list[dict]:
    out = []
    for section in sections:
        recipients = sids.intersection(section["sids"])
        if not recipients:
            continue
        item = {**section, "sids": sorted(recipients)}
        if "parts" in item and recipients != set(section["sids"]):
            item["parts"] = _bounty_parts_for(item["parts"], recipients)
            with i18n.use_lang(item["locale"]):
                item["text"] = _bounty_parts_text(item["parts"], recipients)
        out.append(item)
    return out


def _section_parts(sections: list[dict]) -> list[dict]:
    return [part for row in sections for part in row.get("parts", [row])]


def _valid_push_parts(parts, sids: set[str]) -> bool:
    return (
        isinstance(parts, list)
        and bool(parts)
        and all(
            isinstance(part, dict)
            and isinstance(part.get("text"), str)
            and bool(part["text"])
            and isinstance(part.get("sids"), list)
            and bool(part["sids"])
            and all(isinstance(sid, str) and sid in sids for sid in part["sids"])
            for part in parts
        )
    )


def _bounty_retry_chunks(
    progress: LiteralProgress, parts: list[dict], sids: set[str], body: str
) -> LiteralProgress:
    """收件人减少后，把旧分片边界投影到仍有订阅的赏金行（含行中断点）。"""
    original = "".join(progress.chunks)
    if body == original:
        return progress
    ranges = []
    old_end = new_end = 0
    for part in parts:
        text = part["text"]
        old_start = original.index(text, old_end)
        old_end = old_start + len(text)
        if sids.intersection(part["sids"]):
            new_start = body.index(text, new_end)
            new_end = new_start + len(text)
            ranges.append((old_start, old_end, new_start))

    result = LiteralProgress()
    offset = copied = 0
    for i, chunk in enumerate(progress.chunks):
        offset += len(chunk)
        end = next(
            (new + max(0, offset - start) for start, stop, new in ranges if offset < stop),
            len(body),
        )
        if end > copied:
            result.chunks.append(body[copied:end])
            if i < progress.confirmed:
                result.confirmed += 1
            copied = end
    return result
