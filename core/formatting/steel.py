"""钢铁之路与裂罅碎片商店。"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from .. import display_time, i18n, paths
from ..display_values import relic_asset_name
from ..game_terms import language_term, term
from ..ui_messages import ui
from ..card_document import DisplayRows

from .common import _in_en, countdown, mission_cn


def fmt_steel_path(sp: Optional[dict]) -> tuple[str, list[str]]:
    if not sp:
        return (
            ui("steel_path.title"),
            [
                ui("steel_path.unavailable"),
                ui("steel_path.fissure_tip"),
            ],
        )
    lines = []
    if sp.get("currentReward"):
        lines.append(
            ui(
                "steel_path.reward_line",
                reward=sp["currentReward"],
                remaining=sp.get("remaining", "?"),
            )
        )
    inc = sp.get("incursions") or []
    for i, it in enumerate(inc[:8], 1):
        lines.append(f"{i}. {it.get('node', '?')} · {mission_cn(it.get('missionType', ''))}")
    return (
        ui("steel_path.rotation_title"),
        lines or [ui("steel_path.no_incursions")],
    )


# ---------------------------------------------------------------------------
# 警报 / 入侵 / 仲裁 / 赤毒 / 新闻 / 电波
# ---------------------------------------------------------------------------


_STEEL_SHOP_CACHE: Optional[dict] = None

_PALLADINO_SHOP_CACHE: Optional[dict] = None


def steel_shop() -> dict:
    """钢铁精华兑换表（core/data/de/steel_shop.json）。"""
    global _STEEL_SHOP_CACHE
    if _STEEL_SHOP_CACHE is None:
        try:
            p = paths.PKG_DATA / "de" / "steel_shop.json"
            _STEEL_SHOP_CACHE = json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            _STEEL_SHOP_CACHE = {}
    return _STEEL_SHOP_CACHE


def palladino_shop() -> dict:
    """Palladino 裂罅碎块兑换表（core/data/de/palladino_shop.json）。"""
    global _PALLADINO_SHOP_CACHE
    if _PALLADINO_SHOP_CACHE is None:
        try:
            p = paths.PKG_DATA / "de" / "palladino_shop.json"
            _PALLADINO_SHOP_CACHE = json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            _PALLADINO_SHOP_CACHE = {}
    return _PALLADINO_SHOP_CACHE


def utc_today() -> str:
    """今天的 UTC 日期（YYYY-MM-DD）——日历推送与卡面同钟（formatters._now）。"""
    return display_time.utc_now().astimezone(timezone.utc).date().isoformat()


def rotation_window(data: dict, default_hours: int = 168) -> tuple[int, Optional[str]]:
    """轮换数据（rotations.json 单项）的**窗口序号**与下次换轮 ISO。

    ★ C4（2026-10-03）：push 的换轮点检测与卡面（rotations.py::_rotation_lines）
    同一套锚点算法 —— epoch 起算 floor((now-epoch)/period)。返回
    (passed, next_iso)；数据缺失 (0, None)。内容映射（anchor_week/anchor_idx
    取模）由调用方按各自模式做。
    """
    try:
        epoch = datetime.fromisoformat(data.get("epoch") or "")
        hours = data.get("period_hours", default_hours)
        if isinstance(hours, bool) or not isinstance(hours, (str, int)) or int(hours) <= 0:
            return 0, None
        period = timedelta(hours=int(hours))
        passed = (display_time.utc_now() - epoch) // period
        nxt = (epoch + (passed + 1) * period).isoformat()
    except (AttributeError, TypeError, ValueError, OverflowError):
        return 0, None
    return passed, nxt


def weekly_reset_info(data: dict) -> tuple[int, Optional[str]]:
    """通用「周一 00:00 UTC」周周期号与下次重置 ISO；数据缺失 (0, None)。

    ★ 2026-10-03（A3）：碎银兑换（Palladino）用 —— 其库存常驻、**无轮换**，
    只有每周限购在周一重置；卡面倒计时与「蹲 碎银兑换」换周检测**同源此处**。
    """
    return rotation_window(data.get("rotation") if isinstance(data, dict) else {})


def steel_rotation_index(data: dict) -> tuple[int, Optional[str]]:
    """钢精兑换当前轮换序号（0 基）与下次轮换时间 ISO；数据缺失 (0, None)。

    ★ 2026-10-03（A2）：push 的「换轮点检测」与卡面推算**同源此处** ——
    别再写第二份推算。轮换锚点见 data["rotation"]（每周一 00:00 UTC）。
    """
    weekly = data.get("weekly") or []
    if not weekly:
        return 0, None
    rot = data.get("rotation") or {}
    try:
        epoch = datetime.fromisoformat(rot.get("epoch") or data.get("weekly_epoch", ""))
        hours = int(rot.get("period_hours") or data.get("weekly_period_hours") or 168)
        base = int(rot.get("index_at_epoch", 0))
        # 用 floor 除法保证 epoch 之前/之后都能得到非负的周期数
        n = int((display_time.utc_now() - epoch).total_seconds() // 3600 // max(1, hours))
        idx = (base + n) % len(weekly)
        nxt_reset = (epoch + timedelta(hours=(n + 1) * hours)).isoformat()
    except Exception:  # noqa: BLE001
        return 0, None
    return idx, nxt_reset


# 钢精 / 碎银兑换表（core/data/de/*.json）只有简中名；英文模式按中文原名查此表，
# 查不到就原样显示（不猜）。英文名取自 DE languages_en 与 wiki。
_SHOP_NAME_EN = {
    "裂罅破解器（每周限购 1）": "Veiled Riven Cipher (1 per week)",
    "主武器赋能适配器": "Primary Arcane Adapter",
    "副武器赋能适配器": "Secondary Arcane Adapter",
    "架式 Forma 蓝图": "Stance Forma Blueprint",
    "10,000 赤毒（每周限购 25）": "10,000 Kuva (25 per week)",
    "遗物组合包 · 3 个随机遗物（每周限购 25）": "Relic Pack (3x Void Relics) (25 per week)",
    "比沙莫护肩套装（Bishamo Pauldrons）": "Bishamo Pauldrons Blueprint Set",
    "比沙莫胸甲套装（Bishamo Cuirass）": "Bishamo Cuirass Blueprint Set",
    "比沙莫头盔套装（Bishamo Helmet）": "Bishamo Helmet Blueprint Set",
    "比沙莫护胫套装（Bishamo Greaves）": "Bishamo Greaves Blueprint Set",
    "三轨幻纹": "Trio Orbit Ephemera",
    "颅骨幻纹（Crania Ephemera）": "Crania Ephemera",
    "制衡": "Counterbalance",
    "Teshin 摇头娃娃": "Noggle Statue - Teshin",
    "奥罗金茶具": "Orokin Tea Set",
    "Gauss 战斗姿态浮印": "Gauss in Action Glyph",
    "Grendel 战斗姿态浮印": "Grendel in Action Glyph",
    "Protea 战斗姿态浮印": "Protea In Action Glyph",
    "Xaku 战斗姿态浮印": "Xaku in Action Glyph",
    "《老师》地球场景": "The Teacher Earth Scene",
    "《老师》道场场景": "The Teacher Dojo Scene",
    "《老师》反应堆场景": "The Teacher Reactor Scene",
    "《老师》飞船场景": "The Teacher Ship Scene",
    "《老师》曲目": "The Teacher",  # /Lotus/Language/OldPeace/TheTeacherSongName
    "Umbra Forma 蓝图": "Umbra Forma Blueprint",
    "50,000 赤毒": "50,000 Kuva",
    "组合枪裂罅 Mod": "Kitgun Riven Mod",
    "3 × Forma": "3 × Forma",
    "Zaw 裂罅 Mod": "Zaw Riven Mod",
    "30,000 内融核心": "30,000 Endo",
    "步枪裂罅 Mod": "Rifle Riven Mod",
    "霰弹枪裂罅 Mod": "Shotgun Riven Mod",
    "150,000 现金": "150,000 Credits",
    "6,000 内融核心": "6,000 Endo",
    "35,000 赤毒": "35,000 Kuva",
    "安魂遗物 I": "Requiem I Relic",
    "安魂遗物 II": "Requiem II Relic",
    "安魂遗物 III": "Requiem III Relic",
    "安魂遗物 IV": "Requiem IV Relic",
    "安魂通牒": "Requiem Ultimatum",
    "裂罅 Mod": "Riven Mod",
    "裂罅转化器": "Riven Transmuter",
    "裂罅破解器": "Veiled Riven Cipher",
    "钢铁守望场景": "Iron Wake Scene",
    "Rell 的 Donda": "Rell's Donda",
    "Rell 的愤怒表情卡牌": "Rell's Anger Emotile",
    "Rell 的焦虑表情卡牌": "Rell's Anxiety Emotile",
    "Rell 的无聊表情卡牌": "Rell's Boredom Emotile",
    "Rell 的困惑表情卡牌": "Rell's Confusion Emotile",
    "Rell 的厌恶表情卡牌": "Rell's Disgust Emotile",
    "Rell 的尴尬表情卡牌": "Rell's Embarrassment Emotile",
    "Rell 的兴奋表情卡牌": "Rell's Excitement Emotile",
    "Rell 的疲惫表情卡牌": "Rell's Fatigue Emotile",
    "Rell 的恐惧表情卡牌": "Rell's Fear Emotile",
    "Rell 的快乐表情卡牌": "Rell's Happiness Emotile",
    "Rell 的饥饿表情卡牌": "Rell's Hunger Emotile",
    "Rell 的任性表情卡牌": "Rell's Petulance Emotile",
    "Rell 的自豪表情卡牌": "Rell's Pride Emotile",
    "Rell 的悲伤表情卡牌": "Rell's Sadness Emotile",
    "Rell 的害羞表情卡牌": "Rell's Shyness Emotile",
    "Rell 的惊讶表情卡牌": "Rell's Surprise Emotile",
}

_STEEL_GROUP_EN = {
    "强化与资源": "Upgrades & Resources",
    "护甲与幻纹": "Armor & Ephemera",
    "模组与装饰": "Mods & Decor",
    "战甲战斗姿态浮印": "Warframe Action Glyphs",
    "《老师》摄影棚系列": "The Teacher Photobooth Series",
}

_STEEL_GROUP_IDS = {
    "Upgrades & Resources": "upgrades",
    "Armor & Ephemera": "armor",
    "Mods & Decor": "decor",
    "Warframe Action Glyphs": "glyphs",
    "The Teacher Photobooth Series": "capture",
}


def _shop_name(name: str) -> str:
    english = _SHOP_NAME_EN.get(name, name)
    if not i18n.uses_tc_pack():
        if i18n.is_en():
            return english
        # 仅去掉词典确认的英文同名后缀，保留每周限购、份数、未收录的原文。
        base, _, alias = name.partition("（")
        if alias and alias.endswith("）") and name in _SHOP_NAME_EN:
            if alias[:-1] == english.removesuffix(" Blueprint Set"):
                return base
        return name
    match = re.search(r" \((\d+) per week\)$", english)
    base = english[: match.start()] if match else english
    amount = re.match(r"^([\d,]+) (Kuva|Endo|Credits)$", base)
    if match_relic := re.fullmatch(r"Requiem ([IV]+) Relic", base):
        label = relic_asset_name("Requiem", match_relic[1])
    elif amount:
        key = {
            "Endo": "/Lotus/Language/Game/Marker_FusionBundle",
            "Kuva": "/Lotus/Language/Items/Kuva",
            "Credits": "/Lotus/Language/CompanionApp/Credits",
        }[amount[2]]
        label = f"{amount[1]} {language_term(key, official_en=amount[2]).display()}"
    elif base == "Counterbalance":
        label = language_term(
            "/Lotus/Language/Mods/WeaponRecoilShotgunMod", official_en=base
        ).display()
    else:
        official_en = base if name in _SHOP_NAME_EN else ""
        label = term(
            "asset:shop/item/" + base.casefold(), "name", official_en=official_en
        ).display()
    if base == "The Teacher":
        label = ui("steel_shop.teacher_track", name=label)
    if match:
        label += ui("steel_shop.item_limit", count=match[1])
    return label


def _steel_rotation(data: dict) -> tuple[list[str], Optional[str], int]:
    """推算本周/下周轮换商品。

    轮换锚点写在 data["rotation"]：epoch 时刻生效的是 index_at_epoch 号条目，
    之后每 period_hours 小时整体前移一格（官方「左移」顺序）。
    返回 (预览行列表, 下次轮换时间 ISO, 轮次序号 1..N)。

    Args:
        data: steel_shop.json 内容。

    Returns:
        (lines, next_reset_iso, cycle_no)；数据缺失时 lines 为空。
    """
    weekly = data.get("weekly") or []
    if not weekly:
        return [], None, 0
    idx, nxt_reset = steel_rotation_index(data)
    cur = weekly[idx]
    nxt = weekly[(idx + 1) % len(weekly)]
    if i18n.uses_tc_pack():
        lines = [
            ui(
                "steel_shop.current",
                name=_shop_name(cur["name"]),
                cost=cur["cost"],
                week=idx + 1,
                weeks=len(weekly),
            ),
            ui("steel_shop.next", name=_shop_name(nxt["name"]), cost=nxt["cost"]),
        ]
        if nxt_reset:
            lines[1] += ui("steel_shop.rotation", remaining=_in_en(countdown(nxt_reset)))
        return lines, nxt_reset, idx + 1
    lines = [
        (
            f"◆ This week's rotation: {_shop_name(cur['name'])} ({cur['cost']} Essence)"
            f" ｜ Week {idx + 1}/{len(weekly)} · limit 1 per week"
            if i18n.is_en()
            else f"◆ 本周轮换：{cur['name']}（{cur['cost']} 精华）｜第 {idx + 1}/{len(weekly)} 周 · 每周限购 1 次"
        ),
    ]
    if nxt_reset:
        lines.append(
            (
                f"◆ Next week's rotation: {_shop_name(nxt['name'])} ({nxt['cost']} Essence)"
                f" ｜ Rotation {_in_en(countdown(nxt_reset))}"
                if i18n.is_en()
                else f"◆ 下周轮换：{nxt['name']}（{nxt['cost']} 精华）｜距轮换 剩余 {countdown(nxt_reset)}"
            )
        )
    else:
        lines.append(
            (
                f"◆ Next week's rotation: {_shop_name(nxt['name'])} ({nxt['cost']} Essence)"
                if i18n.is_en()
                else f"◆ 下周轮换：{nxt['name']}（{nxt['cost']} 精华）"
            )
        )
    return lines, nxt_reset, idx + 1


def fmt_steel_essence_shop() -> tuple[str, list[str]]:
    """钢铁之路 → 钢铁精华兑换（Teshin 荣誉商店）。

    常驻商品按 json 里的 `group` 字段分组展示；每周轮换按官方 8 周循环推算，
    轮换时刻与执刑官猎杀同步（周一 00:00 UTC）。

    Returns:
        (标题, 正文行列表)。
    """
    data = steel_shop()
    if not data:
        return (
            ui("steel_shop.title"),
            [ui("steel_shop.missing")],
        )
    weekly = data.get("weekly") or []
    evergreen = data.get("evergreen") or []

    lines: list[str] = []
    rot_lines, _, _ = _steel_rotation(data)
    lines.extend(rot_lines)

    lines.append(ui("steel_shop.stock", v1=len(evergreen)))
    last_group = None
    display = DisplayRows("steelpath", intro=list(lines))
    group_label = ui("steel_shop.items").removeprefix("◆ ").strip()
    for it in evergreen:
        grp = it.get("group")
        # 分组标题只在切换分组时输出，避免同一分类反复出现
        if grp and grp != last_group:
            english = _STEEL_GROUP_EN.get(grp, grp)
            code = _STEEL_GROUP_IDS.get(english)
            group_label = (
                ui("steel_shop.group_" + code)
                if i18n.uses_tc_pack() and code
                else english
                if i18n.is_en()
                else grp
            )
            lines.append(f"◆ {group_label}")
            last_group = grp
        elif last_group is None and not any(ln.startswith("· ") for ln in lines[-1:]):
            lines.append(ui("steel_shop.items"))
            last_group = ""
        label = _shop_name(it["name"])
        cost = ui("steel_shop.item", name="", cost=it["cost"]).removeprefix("·").strip()
        display.items.append(dict(section=group_label, offer=label, costs=cost))
        lines.append(
            (
                f"· {_shop_name(it['name'])}　{it['cost']} Essence"
                if i18n.is_en()
                else f"· {_shop_name(it['name'])}　{it['cost']} 精华"
            )
            if not i18n.uses_tc_pack()
            else ui("steel_shop.item", name=_shop_name(it["name"]), cost=it["cost"])
        )

    total_all = sum(int(i.get("cost", 0)) for i in evergreen) + sum(
        int(w.get("cost", 0)) for w in weekly
    )
    lines.append(ui("steel_shop.source_note"))
    lines.append(ui("steel_shop.total", v1=total_all))
    display.notes = lines[-2:]
    return (ui("steel_shop.title"), display.attach(lines) if display.items else lines)


def fmt_sliver_shop() -> tuple[str, list[str]]:
    """碎银兑换 = Palladino 裂罅碎块商店（地球「钢铁守望」）。

    ★ 2026-10-03 取证：全表**常驻、无轮换库存**；每项有每周限购，
    **周一 00:00 UTC 重置**（wiki 原文 Purchase limits reset on Monday
    00:00 UTC）。数据 core/data/de/palladino_shop.json，中文名 DE 官方。
    """
    data = palladino_shop()
    if not data:
        return (
            ui("sliver_shop.title"),
            [ui("sliver_shop.missing")],
        )
    items = data.get("evergreen") or []
    _n, nxt = weekly_reset_info(data)
    lines: list[str] = []
    if nxt:
        lines.append(
            ui("sliver_shop.reset", remaining=_in_en(countdown(nxt)))
            if i18n.uses_tc_pack()
            else (
                f"◆ Limits reset: Mon 00:00 UTC ｜ Reset {_in_en(countdown(nxt))}"
                if i18n.is_en()
                else f"◆ 限购重置：周一 00:00 UTC｜距重置 剩余 {countdown(nxt)}"
            )
        )
    lines.append(ui("sliver_shop.stock", v1=len(items)))
    lines += [
        ui("sliver_shop.list"),
        ui("sliver_shop.columns"),
    ]
    display = DisplayRows("slivershop", intro=lines[:-2])
    localized = i18n.is_en() or i18n.uses_tc_pack()
    for it in items:
        label = _shop_name(it["name"]) if localized else it["name"]
        limit = str(it.get("limit") or "—")
        cost = ui("sliver_shop.item", name="", cost=it["cost"], limit="").removeprefix("·").strip()
        display.items.append(dict(offer=label, costs=cost, limit=limit))
        lines.append(ui("sliver_shop.item", name=label, cost=it["cost"], limit=limit))
    lines.append(ui("sliver_shop.source_note"))
    display.notes = lines[-1:]
    return (ui("sliver_shop.title"), display.attach(lines) if display.items else lines)


def release_steel() -> None:
    global _STEEL_SHOP_CACHE, _PALLADINO_SHOP_CACHE
    _STEEL_SHOP_CACHE = _PALLADINO_SHOP_CACHE = None
