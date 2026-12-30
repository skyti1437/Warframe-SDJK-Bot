"""两家周商店的静态目录、运行副本与字段转换。网络通道、权限和并发由客户端管理。"""

from __future__ import annotations

import json
from pathlib import Path
import re

from . import paths
from .logging_compat import logger
from .rotation_snapshots import _ENGLISH_MONTHS


def reset_schedule(key: str) -> tuple[int, int]:
    """两家商店按静态目录换周。运行快照不得改写刷新时间。"""
    try:
        source = Path(__file__).resolve().parent / "data/rotations.json"
        section = json.loads(source.read_text(encoding="utf-8"))[key]
        day, hour = int(section.get("reset_weekday", 0)), int(section.get("reset_hour_utc", 0))
        if 0 <= day < 7 and 0 <= hour < 24:
            return day, hour
    except (OSError, ValueError, TypeError, AttributeError, KeyError, OverflowError):
        pass
    return 0, 0


def runtime_ready(label: str) -> bool:
    if paths.run_dir().resolve() == paths.PKG_DATA.resolve():
        logger.warning("%s刷新未注入运行目录，已跳过以保护包内静态数据", label)
        return False
    return True


def snapshot(name: str, load) -> dict:
    """只合并静态元数据。即使离线时包内样本未过期，也不能作为当周货单。"""
    seed = load(paths.PKG_DATA / name)
    root = paths.run_dir()
    cached = load(root / name) if root.resolve() != paths.PKG_DATA.resolve() else {}
    data = dict(cached) if isinstance(cached, dict) else {}
    if isinstance(seed, dict):
        for key, value in seed.items():
            if key.startswith("_") and (
                not data.get(key) or not isinstance(data[key], type(value))
            ):
                data[key] = value
    return data


def save(name: str, row: dict):
    """拒绝写入静态目录。调用方校验会话和换周边界后同步提交。"""
    if paths.run_dir().resolve() == paths.PKG_DATA.resolve():
        raise ValueError("未配置运行目录")
    paths.atomic_write_text(
        paths.write_path(name), json.dumps(row, ensure_ascii=False, indent=1) + "\n", mode=0o644
    )


def acrithis_document(snap: dict, payload: dict) -> dict:
    items: list[dict] = []
    for it in payload["items"]:
        ent = {"name": str(it["name"])}
        if it.get("qty") is not None:
            ent["qty"] = it["qty"]
        if it.get("price") is not None:
            ent["price"] = it["price"]
        items.append(ent)
    return {
        **snap,  # 保留 _en_catalog / _reset_rule 等
        "expiry": payload["expiry"],
        "channel": "bot-data",
        "observed": payload.get("observed") or "",
        "items": items,
        "source": (
            payload.get("source")
            or "社区快照（wiki《Acrithis/Current Offerings》经有 FS 的机器发布）"
        ),
    }


def natahgasa_document(snap: dict, payload: dict) -> dict:
    item_cat = snap.get("_en_catalog") or {}
    res_cat = snap.get("_resource_catalog") or {}
    items: list[dict] = []
    for it in payload["items"]:
        en = str(it.get("en") or "")
        ent = item_cat.get(en) if en else None
        zh_name = str(it.get("name") or (ent["name"] if isinstance(ent, dict) else en))
        costs = []
        for c in it["costs"]:
            c_en = str(c.get("en") or "")
            c_zh = str(c.get("name") or res_cat.get(c_en) or c_en)
            costs.append({"name": c_zh, **({"en": c_en} if c_en else {}), "qty": c["qty"]})
        items.append(
            {
                "name": zh_name,
                **({"en": en} if en else {}),
                "pack_qty": it.get("pack_qty"),
                "badge_count": it.get("badge_count"),
                "weekly_limit": it.get("weekly_limit"),
                "personal_remaining": it.get("personal_remaining"),
                "costs": costs,
            }
        )
    return {
        **{k: v for k, v in snap.items() if k != "updated_label"},
        "expiry": payload["expiry"],
        "channel": "bot-data",
        "observed": payload["observed"],
        **({"updated_label": payload["updated_label"]} if payload.get("updated_label") else {}),
        "items": items,
        "source": (
            payload.get("source") or "社区快照（wiki《Natahgasa》当期 Wares 经有 FS 的机器发布）"
        ),
    }


def expand_mw_current(value: str) -> str:
    """展开 MediaWiki 魔法词 ``{{CURRENTMONTHNAME}} {{CURRENTDAY}}, {{CURRENTYEAR}}``。

    ★ 2026-10-05：wiki 编辑把 ``AcrithisObserved`` 从字面日期改成了这串魔法词
    （页面自注「Current UTC date (copy this into AcrithisObserved)」）——
    旧解析按 ``[^}]*`` 只截到 ``{{CURRENTMONTHNAME``，日期解析必失败 ⇒
    刷新恒 ``failed``、新货单永远落不了盘。按 MediaWiki 语义展开为
    **当前 UTC 日期**；不含魔法词的原样返回。
    """
    if "{{CURRENT" not in value:
        return value
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    out = re.sub(r"\{\{\s*CURRENTMONTHNAME\s*\}\}", _ENGLISH_MONTHS[now.month - 1], value)
    out = re.sub(r"\{\{\s*CURRENTDAY2?\s*\}\}", str(now.day), out)
    out = re.sub(r"\{\{\s*CURRENTYEAR\s*\}\}", str(now.year), out)
    return out.strip()


def parse_acrichis_current(raw: str) -> dict:
    """解析 wiki《Acrithis/Current Offerings》子页 wikitext（社区当期 5 件上报）。

    子页是 vardefine 模板：``{{#vardefine:AcrithisObserved|September 21, 2026}}``
    + ``AcrithisItem1..5``；注释块里带 15 件合法名单（校验用）。经
    FlareSolverr 抓回时 ``<>`` 被转义进 ``<pre>``，先整体 unescape 再解析，
    两种形态（转义/纯 wikitext）都能吃。解析不出 5 件返回空 dict。

    ★ 2026-10-05：``AcrithisObserved`` 的取值可能是魔法词模板
    （``{{CURRENTMONTHNAME}} {{CURRENTDAY}}, {{CURRENTYEAR}}``，见
    `_expand_mw_current`）——取值按「| 之后到模板收尾 ``}}``」整段截取，
    不能再按 ``[^}]*`` 截（会切在魔法词的第一个 ``}`` 上）。
    """
    import html as _html

    text = _html.unescape(raw or "")
    m = re.search(r"\{\{#vardefine:AcrithisObserved\|([^\n]*)", text)
    value = re.sub(r"<!--.*$", "", m.group(1)) if m else ""
    cut = value.rfind("}}")  # 模板自身收尾
    if cut >= 0:
        value = value[:cut]
    observed = expand_mw_current(value.strip())
    items: list[str] = []
    for i in range(1, 6):
        m = re.search(r"\{\{#vardefine:AcrithisItem" + str(i) + r"\|([^}]*)\}\}", text)
        if not m or not m.group(1).strip():
            return {}
        items.append(m.group(1).strip())
    valid: set[str] = set()
    for m in re.finditer(r"<!--\s*(.*?)\s*-->", text, flags=re.S):
        for line in m.group(1).splitlines():
            line = line.strip()
            if line and not line.lower().startswith("valid item names"):
                valid.add(line)
    return {"observed": observed, "items": items, "valid": sorted(valid)}
