"""紫卡周报与未开紫卡。"""

from __future__ import annotations

from typing import Optional

from .. import i18n
from ..card_document import CardPage
from ..display_time import format_time
from ..ui_messages import ui

from .common import page_window
from .ranks import _fmt_p


# DE 周报 itemType → 中文分类（「主武」= 步枪+霰弹枪合并，「副武」= 手枪）
_RIVEN_ITEM_TYPE = {
    "近战": ("Melee Riven Mod",),
    "步枪": ("Rifle Riven Mod",),
    "霰弹枪": ("Shotgun Riven Mod",),
    "手枪": ("Pistol Riven Mod",),
    "空战": ("Archgun Riven Mod",),
    "Zaw": ("Zaw Riven Mod",),
    "组合枪": ("Kitgun Riven Mod",),
    "主武": ("Rifle Riven Mod", "Shotgun Riven Mod"),
    "副武": ("Pistol Riven Mod",),
}


def _riven_pair(entries: list[dict], itypes: tuple, veiled: bool = False) -> dict:
    """把周报条目按武器聚合：{compat: {"m0","p0","m1","p1","pop"}}。

    compatibility 为 null 的条目是**未开紫卡** —— 每个武器类别各有一条
    （步枪未开/手枪未开/…）。必须按 itemType 分键，否则会互相覆盖只剩一条
    （上一版就因为都挤进 None 键，五组里只显示出一行 590p）；
    且武器组聚合时要把它们排除（veiled=False），不然「未开·步枪」会混进
    步枪武器榜里。
    """
    itypes = set(itypes)
    out: dict[str, dict] = {}

    def add(e: dict):
        c = e.get("compatibility")
        if c is None:
            if not veiled:
                return
            c = "未开·" + e["itemType"]
        d = out.setdefault(c, {"m0": None, "p0": None, "m1": None, "p1": None})
        if e.get("rerolled"):
            d["m1"], d["p1"] = e.get("median"), e.get("pop")
        else:
            d["m0"], d["p0"] = e.get("median"), e.get("pop")

    for e in entries:
        if e.get("itemType") in itypes:
            add(e)
    return out


# 官方物品名「<类别> Riven Mod」（DE 词表），未开状态按 WM 的写法加 (Veiled)
_VEILED_TYPE_EN = {
    "Melee": "Melee Riven Mod (Veiled)",
    "Rifle": "Rifle Riven Mod (Veiled)",
    "Shotgun": "Shotgun Riven Mod (Veiled)",
    "Pistol": "Pistol Riven Mod (Veiled)",
    "Archgun": "Archgun Riven Mod (Veiled)",
    "Zaw": "Zaw Riven Mod (Veiled)",
    "Kitgun": "Kitgun Riven Mod (Veiled)",
    "Robotic": "Companion Weapon Riven Mod (Veiled)",
    "Amalgam": "Amalgam Riven Mod (Veiled)",
}

_RIVEN_CAT_EN = {
    "近战": "Melee",
    "步枪": "Rifle",
    "霰弹枪": "Shotgun",
    "手枪": "Pistol",
    "空战": "Archgun",
    "Zaw": "Zaw",
    "组合枪": "Kitgun",
    "主武": "Primary",
    "副武": "Secondary",
    "未开": "Unrevealed",
}

_VEILED_TYPE_UI_KEYS = {
    "Melee": "riven.veiled_type_melee",
    "Rifle": "riven.veiled_type_rifle",
    "Shotgun": "riven.veiled_type_shotgun",
    "Pistol": "riven.veiled_type_pistol",
    "Archgun": "riven.veiled_type_archgun",
    "Zaw": "riven.veiled_type_zaw",
    "Kitgun": "riven.veiled_type_kitgun",
    "Robotic": "riven.veiled_type_robotic",
    "Amalgam": "riven.veiled_type_amalgam",
}


def _veiled_name(key: str) -> str:
    """未开紫卡类别名（键为 DE 的 Melee / Rifle / … 英文类别）。"""
    ui_key = _VEILED_TYPE_UI_KEYS.get(key)
    if ui_key:
        return ui(ui_key)
    return ui("riven.veiled_type_fallback", key=key)


_VEILED_TYPE_ZH = {
    "Melee": "近战未开紫卡",
    "Rifle": "步枪未开紫卡",
    "Shotgun": "霰弹枪未开紫卡",
    "Pistol": "手枪未开紫卡",
    "Archgun": "空战未开紫卡",
    "Zaw": "Zaw 未开紫卡",
    "Kitgun": "组合枪未开紫卡",
    "Robotic": "守护未开紫卡",
    "Amalgam": "融合未开紫卡",
}

# 「wr 未开」不带类别时用的固定展示顺序（与 _VEILED_SLUGS 的键一致）
_VEILED_ORDER = ("Melee", "Rifle", "Shotgun", "Pistol", "Archgun", "Kitgun", "Zaw", "Robotic")


def fmt_wm_veiled_summary(stats: dict) -> tuple[str, list[str]]:
    """「wr 未开」不带类别：列 8 个类别当前中位/最低/最高（数据源 `wm_veiled_stats`）。

    ★ 2026-10-23 加：玩家报「wr 手枪未开 搜不到」，顺手给无类别时一个总览入口。
    """
    if not stats:
        return (
            ui("riven.veiled_wm_title"),
            [ui("riven.veiled_wm_empty")],
        )
    lines = [
        ui("riven.veiled_wm_heading"),
        ui("riven.veiled_wm_columns"),
    ]
    for key in _VEILED_ORDER:
        d = stats.get(key)
        if not d:
            continue
        lines.append(
            "· "
            + "　".join(
                [
                    _veiled_name(key),
                    _fmt_p(d.get("median")),
                    _fmt_p(d.get("min")),
                    _fmt_p(d.get("max")),
                ]
            )
        )
    lines.append(ui("riven.veiled_wm_tip"))
    return (ui("riven.veiled_prices_title"), lines)


# 「WM挂单 vs 周报参考价」的变化：相对偏离不足此值记「≈」（挂单价≠成交价，只看大幅偏离）
_RIVEN_NOW_FLAT = 0.15


def _riven_delta(ref, now) -> str:
    """周报参考价 → WM 挂单中位的变化：``▲133%`` / ``▼19%`` / ``≈`` / ``—``（缺数）。"""
    if not ref or not now:
        return "—"
    r = float(now) / float(ref) - 1
    if abs(r) < _RIVEN_NOW_FLAT:
        return "≈"
    return f"{'▲' if r > 0 else '▼'}{abs(r) * 100:.0f}%"


def _riven_row(
    name: str, d: dict, veiled: bool = False, *, now: Optional[dict] = None, with_now: bool = False
) -> str:
    """紫卡榜一行：武器　0洗中位　0洗热度　已洗中位　已洗热度　参考价［　WM挂单　变化］。

    ``with_now``（2026-10-25）：管理员手动拉过 WM 现价时追加两列；``now`` = 该武器的快照行
    （``median`` = 挂单最低 20 条中位），没抓到的武器两列写「—」。
    """
    if veiled:  # 未开卡只有一张「中位 + 热度」，放进 0 洗列
        d = {"m0": d.get("m0"), "p0": d.get("p0"), "m1": None, "p1": None}
    ref = min([x for x in (d.get("m0"), d.get("m1")) if x], default=None)
    cells = [
        name,
        _fmt_p(d.get("m0")),
        f"{d['p0']}%" if d.get("p0") is not None else "—",
        _fmt_p(d.get("m1")),
        f"{d['p1']}%" if d.get("p1") is not None else "—",
        _fmt_p(ref),
    ]
    if with_now:
        med = (now or {}).get("median")
        cells += [_fmt_p(med) if med else "—", _riven_delta(ref, med)]
    return "· " + "　".join(cells)


_RIVEN_HEAD = "　武器　0洗中位　0洗热度　已洗中位　已洗热度　参考价"

_RIVEN_HEAD_EN = "　Weapon　Unrolled Median　Unrolled Pop　Rerolled Median　Rerolled Pop　Ref Price"


def _riven_head(with_now: bool = False) -> str:
    """紫卡热度榜表头；with_now 时追加「WM挂单 / 变化」两列。"""
    return ui("riven.trends_columns") + (ui("riven.trends_columns_now") if with_now else "")


def _riven_now_note(now_ts: str) -> str:
    """WM 现价两列的注脚；没拉过现价时提示管理员可拉。"""
    if not now_ts:
        return ui("riven.trends_now_prompt")
    when = format_time(now_ts, "%Y-%m-%d %H:%M")
    pulled = ui("riven.trends_pulled_at", when=when) if when else ""
    return ui("riven.trends_now_note", pulled=pulled, flat=f"{_RIVEN_NOW_FLAT * 100:.0f}")


def _riven_weapon_name(c, zhmap: dict) -> str:
    """周报条目的武器名：中文模式取 zhmap 译名，英文模式直接用英文原名。"""
    if i18n.is_en():
        return c or "Unrevealed Riven"
    return zhmap.get((c or "").lower()) or c or "未开紫卡"


def fmt_riven_weekly(
    snap: dict, zhmap: dict, *, now: Optional[dict] = None, now_ts: str = ""
) -> tuple[str, list[str]]:
    """裸「紫卡排行」：近战/手枪/步枪/霰弹枪/未开 五组各前五（按周销量热度）。

    ``now`` / ``now_ts``（2026-10-25）：管理员手动拉的 WM 现价（键 = 武器英文名小写），
    有就每行追加「WM挂单 / 变化」两列。
    """
    entries = snap.get("entries") or []
    with_now = bool(now)
    lines: list[str] = []
    for label, itype in (
        (ui("riven.cat_melee"), ("Melee Riven Mod",)),
        (ui("riven.cat_pistol"), ("Pistol Riven Mod",)),
        (ui("riven.cat_rifle"), ("Rifle Riven Mod",)),
        (ui("riven.cat_shotgun"), ("Shotgun Riven Mod",)),
        (ui("riven.cat_archgun"), ("Archgun Riven Mod",)),
    ):
        pool = _riven_pair(entries, itype)
        ranked = sorted(pool, key=lambda c: -(pool[c]["p0"] or 0))[:5]
        if not ranked:
            continue
        lines.append(f"◆ {label}")
        lines.append(_riven_head(with_now))
        for c in ranked:
            name = _riven_weapon_name(c, zhmap)
            lines.append(
                _riven_row(name, pool[c], now=(now or {}).get((c or "").lower()), with_now=with_now)
            )
    when = format_time(snap.get("fetched"))
    lines.append(ui("riven.weekly_sort_note"))
    lines.append(ui("riven.weekly_full_list_tip"))
    lines.append(_riven_now_note(now_ts if with_now else ""))
    lines.append(ui("riven.weekly_fetched_note", when=when or ui("riven.time_unknown")))
    return (ui("riven.trends_title"), lines)


def _riven_page_note(cat: str, page: int, pages: int, veiled: bool = False) -> str:
    """紫卡热度榜的翻页注脚（veiled=True 为「未开」视图，命令词固定为「未开」）。"""
    zh_cat = "未开" if veiled else cat
    en_cat = "unrevealed" if veiled else _RIVEN_CAT_EN.get(cat, cat).lower()
    cat_key = {
        "近战": "riven.cat_melee",
        "手枪": "riven.cat_pistol",
        "步枪": "riven.cat_rifle",
        "霰弹枪": "riven.cat_shotgun",
        "空战": "riven.cat_archgun",
        "组合枪": "riven.cat_kitgun",
        "Zaw": "riven.cat_zaw",
        "未开": "riven.cat_veiled",
        "主武": "riven.cat_primary",
        "副武": "riven.cat_secondary",
    }.get(zh_cat)
    shown_cat = (
        ui(cat_key) if i18n.uses_tc_pack() and cat_key else (en_cat if i18n.is_en() else zh_cat)
    )
    if page < pages:
        return ui(
            "riven.trends_page_next", page=page, pages=pages, cat=shown_cat, next_page=page + 1
        )
    return ui("riven.trends_page_last", page=page, pages=pages)


def fmt_riven_type(
    cat: str,
    snap: dict,
    zhmap: dict,
    page: int = 1,
    page_size: int = 10,
    veiled_wm: Optional[dict] = None,
    now: Optional[dict] = None,
    now_ts: str = "",
    *,
    semantic: CardPage | None = None,
) -> tuple[str, list[str]]:
    """「紫卡排行 类型」：按首要排序 0洗热度降序、次要已洗热度降序；参考价=较低中位。

    ``now`` / ``now_ts``：同 `fmt_riven_weekly`（未开视图不加）。

    ``veiled_wm``：未开紫卡的 WM 实时成交价（``wm_veiled_stats`` 产物）。
    DE 周报的未开条目是一周口径且明显偏高（组合枪/Zaw 报 590-600p，WM 实时
    个位数 P），有 WM 数据时未开视图一律用它。
    """
    if cat == "未开" and veiled_wm:
        rows = sorted(veiled_wm.items(), key=lambda kv: -(kv[1].get("median") or 0))
    elif cat == "未开":
        # 未开紫卡 = compatibility 为 null 的条目，按武器类别各有一条
        # （键形如「未开·Melee Riven Mod」，翻译成中文类别名）。
        # ⚠️ 必须先把条目过滤到只剩未开，否则 itemType 过滤会把该类别
        # 的所有武器都带进来（上一版就因此列出 419 "种"）。
        veiled_entries = [e for e in (snap.get("entries") or []) if not e.get("compatibility")]
        pool = _riven_pair(
            veiled_entries, tuple(e["itemType"] for e in veiled_entries), veiled=True
        )
        rows = sorted(pool.items(), key=lambda kv: -(kv[1]["p0"] or 0))
    else:
        itypes = _RIVEN_ITEM_TYPE.get(cat)
        if not itypes:
            return (
                ui("riven.trends_cat_title", cat=cat),
                [ui("riven.trends_unknown_cat", cat=cat)],
            )
        pool = _riven_pair(snap.get("entries") or [], itypes)
        # 首要排序：0洗热度；次要：已洗热度（均降序）
        rows = sorted(pool.items(), key=lambda kv: (-(kv[1]["p0"] or 0), -(kv[1]["p1"] or 0)))
    _cat_key = {
        "近战": "riven.cat_melee",
        "手枪": "riven.cat_pistol",
        "步枪": "riven.cat_rifle",
        "霰弹枪": "riven.cat_shotgun",
        "空战": "riven.cat_archgun",
        "组合枪": "riven.cat_kitgun",
        "Zaw": "riven.cat_zaw",
        "未开": "riven.cat_veiled",
        "主武": "riven.cat_primary",
        "副武": "riven.cat_secondary",
    }.get(cat)
    cat_disp = ui(_cat_key) if _cat_key else (_RIVEN_CAT_EN.get(cat, cat) if i18n.is_en() else cat)
    cat_title = ui("riven.trends_cat_title", cat=cat_disp)
    if not rows:
        return (
            cat_title,
            [ui("riven.trends_no_records")],
        )
    total = len(rows)
    page, pages = page_window(page, total, page_size)
    if semantic:
        semantic.page_position = (page, pages)
    chunk = rows[(page - 1) * page_size : page * page_size]
    if cat == "未开" and veiled_wm:
        lines = [ui("riven.veiled_wm_heading_median"), ui("riven.veiled_wm_columns")]
        for tkey, d in chunk:
            name = _veiled_name(tkey)
            lines.append(
                "· "
                + "　".join(
                    [name, _fmt_p(d.get("median")), _fmt_p(d.get("min")), _fmt_p(d.get("max"))]
                )
            )
        if semantic:
            semantic.table_from_lines(lines, ("name", "value", "value", "value"), 1, len(lines))
        lines.append(ui("riven.veiled_wm_source_note"))
        if semantic:
            semantic.page_line = len(lines)
        lines.append(_riven_page_note(cat, page, pages, veiled=True))
        return (cat_title, lines)
    lines = [ui("riven.trends_total_header", total=total)]
    with_now = bool(now) and cat != "未开"
    if cat == "未开":
        lines.append(ui("riven.trends_veiled_columns"))
    else:
        lines.append(_riven_head(with_now))
    for c, d in chunk:
        if cat == "未开":
            base_t = (c or "").replace("未开·", "").replace(" Riven Mod", "")
            name = _veiled_name(base_t)
            ref = d.get("m0") or d.get("m1")
            lines.append(
                "· "
                + "　".join(
                    [
                        name,
                        _fmt_p(d.get("m0")),
                        f"{d['p0']}%" if d.get("p0") is not None else "—",
                        _fmt_p(ref),
                    ]
                )
            )
            continue
        name = _riven_weapon_name(c, zhmap)
        lines.append(_riven_row(name, d, now=(now or {}).get((c or "").lower()), with_now=with_now))
    if semantic:
        values = 3 if cat == "未开" else 7 if with_now else 5
        roles = ("name",) + ("value",) * values
        semantic.table_from_lines(lines, roles, 1, len(lines))
    if cat != "未开":
        lines.append(_riven_now_note(now_ts if with_now else ""))
    if semantic:
        semantic.page_line = len(lines)
    lines.append(_riven_page_note(cat, page, pages))
    return (cat_title, lines)
