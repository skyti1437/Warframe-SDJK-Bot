"""周商人的轮换、效价和报价。"""

from __future__ import annotations

from datetime import timedelta
from typing import Optional

from .. import i18n
from ..card_document import DisplayRows
from ..display_time import format_time
from ..game_terms import language_term, term
from ..ui_messages import ui
from ..rotation_snapshots import timestamp, valence_values_stale

from .common import _left, countdown
from .items import official_item_display


_ACRITHIS_EN = {
    "Kuva": "Kuva",
    "FormaBlueprint": "Forma Blueprint",
    "RawMeleeRandomMod": "Melee Riven Mod",
    "RawPistolRandomMod": "Pistol Riven Mod",
    "RawRifleRandomMod": "Rifle Riven Mod",
    "RawShotgunRandomMod": "Shotgun Riven Mod",
    "RawSentinelWeaponRandomMod": "Companion Weapon Riven Mod",
    "WeaponPrimaryArcaneUnlocker": "Primary Arcane Adapter",
    "WeaponSecondaryArcaneUnlocker": "Secondary Arcane Adapter",
    "UtilityUnlocker": "Exilus Warframe Adapter",
    "WeaponUtilityUnlocker": "Exilus Weapon Adapter",
    "OrokinCatalystBlueprint": "Orokin Catalyst Blueprint",
    "OrokinReactorBlueprint": "Orokin Reactor Blueprint",
}

# 言录使周常池的官方简中名（bin 2，13 件；与参考卡一致：
# 主要武器赋能槽连接器 / Forma 蓝图 / 赤毒 / 手枪裂罅 MOD…）
_ACRITHIS_ZH = {
    "Kuva": "赤毒",
    "FormaBlueprint": "Forma 蓝图",
    "RawMeleeRandomMod": "近战裂罅 MOD",
    "RawPistolRandomMod": "手枪裂罅 MOD",
    "RawRifleRandomMod": "步枪裂罅 MOD",
    "RawShotgunRandomMod": "霰弹枪裂罅 MOD",
    "RawSentinelWeaponRandomMod": "守护武器裂罅 MOD",
    "WeaponPrimaryArcaneUnlocker": "主要武器赋能槽连接器",
    "WeaponSecondaryArcaneUnlocker": "次要武器赋能槽连接器",
    "UtilityUnlocker": "战甲特殊功能槽连接器",
    "WeaponUtilityUnlocker": "武器特殊功能槽连接器",
    "OrokinCatalystBlueprint": "奥罗金催化剂蓝图",
    "OrokinReactorBlueprint": "奥罗金反应堆蓝图",
}


def fmt_acrichis_week(data: dict) -> tuple[str, list[str]]:
    """言录使**本周货单**（社区维护快照，含价格）。

    重置规则见 ``core/data/rotations.json`` 的 ``acrichis.reset_*``：
    wiki《Acrithis》**实时**页面写的是「Resets every **Monday** 0:00 UTC」，
    与其它周常同点（Update 32.3 起统一到周一）。实际刷新时刻按显示时区格式化。
    """
    items = data.get("items") or []
    rows = []
    display = DisplayRows("acrichis")
    # 结算货币是 Pathos Clamp，官方简中为**「苦栓」**
    # （/Lotus/Language/Duviri/DuviriDragonDropItemName），
    # 2026-09-17 维护者指正；此前误写成「精华」。
    currency = (
        language_term(
            "/Lotus/Language/Duviri/DuviriDragonDropItemName", official_en="Pathos Clamps"
        ).display()
        if items and i18n.uses_tc_pack()
        else "Pathos Clamps"
        if i18n.is_en()
        else "苦栓"
    )
    for it in items:
        nm = it.get("name") or "?"
        if i18n.uses_tc_pack():
            english = it.get("official_en") or ""
            nm = (
                term(it["path"], "name", official_en=english).display()
                if it.get("path")
                else official_item_display(nm, official_en=english)
            )
        qty = f" ×{it['qty']}" if int(it.get("qty", 1) or 1) != 1 else ""
        offer = f"{nm}{qty}"
        price = it.get("price", "?")
        rows.append(ui("acrichis.item", name=offer, price=price, currency=currency))
        display.items.append(dict(offer=offer, price=f"{price} {currency}"))
    nxt = data.get("next_reset") or data.get("expiry")
    head = ui("acrichis.count", v1=len(items))
    if nxt:
        head += ui("acrichis.refresh", remaining=_left(countdown(nxt)))
    lines = [head]
    if rows:
        lines += [
            ui("acrichis.inventory"),
            ui("acrichis.columns"),
            *rows,
        ]
    if data.get("_price_note"):
        lines.append("※ " + data["_price_note"])
    lines.append(ui("acrichis.snapshot_note"))
    vendor = _acrichis_vendor_name()
    return (ui("acrichis.week_title", vendor=vendor), display.with_context(lines, 1, 3 + len(rows)))


def _acrichis_vendor_name() -> str:
    if i18n.uses_tc_pack():
        return language_term("/Lotus/Language/Labels/MapLegend_Archivist").text
    return "Acrithis" if i18n.is_en() else "言录使"


_ACRITHIS_TC_KEYS: dict[str, tuple[str, ...]] = {
    "Kuva": ("/Lotus/Language/Items/Kuva",),
    "FormaBlueprint": (
        "/Lotus/Language/Items/Forma",
        "/Lotus/Language/Alerts/AlertRewardCategoryBlueprint",
    ),
    "RawMeleeRandomMod": ("/Lotus/Language/Omega/OmegaMeleeMod",),
    "RawPistolRandomMod": ("/Lotus/Language/Omega/OmegaPistolMod",),
    "RawRifleRandomMod": ("/Lotus/Language/Omega/OmegaRifleMod",),
    "RawShotgunRandomMod": ("/Lotus/Language/Omega/OmegaShotgunMod",),
    "RawSentinelWeaponRandomMod": ("/Lotus/Language/Omega/OmegaRifleMod_Sentinel",),
    "WeaponPrimaryArcaneUnlocker": ("/Lotus/Language/Weapons/WeaponPrimaryArcaneUnlockerName",),
    "WeaponSecondaryArcaneUnlocker": ("/Lotus/Language/Weapons/WeaponsecondaryArcaneUnlockerName",),
    "UtilityUnlocker": ("/Lotus/Language/Items/UtilityUnlocker",),
    "WeaponUtilityUnlocker": ("/Lotus/Language/Items/WeaponUtilityUnlocker",),
    "OrokinCatalystBlueprint": (
        "/Lotus/Language/Items/OrokinCatalyst",
        "/Lotus/Language/Alerts/AlertRewardCategoryBlueprint",
    ),
    "OrokinReactorBlueprint": (
        "/Lotus/Language/Items/OrokinReactor",
        "/Lotus/Language/Alerts/AlertRewardCategoryBlueprint",
    ),
}


def fmt_acrichis(
    data: Optional[dict], stale: bool = False, pending: bool = False
) -> tuple[str, list[str]]:
    """言录使（Acrithis）商品**池**。

    ⚠️ DE 不下发每周实际卖哪 5 件（``AcrithisVendorManifest`` 只有池子 + 权重，
    ``numRandomItemPrices`` 说明价格也是每周期随机 roll）。所以这里给的是
    「周常槽会出什么、权重多少」—— 参考机器人那张「本周 5 件」是它自己维护的
    快照，我们不做没有来源的数据。

    ``stale=True`` 表示本周货单快照已过期（此时展示的是候选池），
    必须**明确说出来**，不能让人误以为这就是本周实际在卖的 5 件。
    """
    if pending:
        title, lines = fmt_acrichis(data, stale=False)
        return title + ui("acrichis.pending_suffix"), [
            ui("acrichis.pending_status"),
            *lines,
        ]
    bins = (data or {}).get("bins") or {}
    weekly = bins.get("2") or []
    _stale_sfx = ui("acrichis.stale_suffix")
    vendor = _acrichis_vendor_name()
    if not weekly:
        lines = [ui("acrichis.pool_empty")]
        # ★ 过期提示不能因为「池子也没数据」就被吞掉 —— 那正是最容易让人
        #   以为「查到了」的场景
        if stale:
            lines.append(ui("acrichis.stale_check_ingame"))
        return (ui("acrichis.vendor_title", vendor=vendor) + (_stale_sfx if stale else ""), lines)
    S = "　"
    n_daily = sum(len(bins.get(b) or []) for b in ("0", "1", "3"))
    lines = [
        ui("acrichis.status_stale" if stale else "acrichis.status_pool"),
        ui("acrichis.daily_slots", count=n_daily),
        ui("acrichis.weekly_pool"),
        ui("acrichis.pool_columns"),
    ]
    for it in weekly:
        if i18n.uses_tc_pack():
            en_key = it.get("en") or ""
            keys = _ACRITHIS_TC_KEYS.get(en_key)
            if keys:
                nm = " ".join(language_term(k).text for k in keys)
            else:
                nm = official_item_display(
                    _ACRITHIS_EN.get(en_key, en_key), it.get("name") or en_key or "?"
                )
        elif i18n.is_en():
            nm = _ACRITHIS_EN.get(it.get("en") or "", it.get("en") or it.get("name") or "?")
        else:
            nm = _ACRITHIS_ZH.get(it.get("en") or "", it.get("name") or it.get("en") or "?")
        qty = f" ×{it['qty']}" if int(it.get("qty", 1) or 1) != 1 else ""
        lines.append(f"· {nm}{qty}{S}{it.get('pct', 0)}%")
    if stale:
        lines.append(ui("acrichis.stale_pool_note"))
    else:
        lines.append(ui("acrichis.random_price_note"))
    return (
        ui("acrichis.pool_title", vendor=vendor) + (_stale_sfx if stale else ""),
        lines,
    )


# 渡域材料有语言键，但部分没有物品资产绑定。
_NATAHGASA_RESOURCE_KEYS = {
    "Chips": "TauFornaxResourceChipsName",
    "Hive-Drowned Core": "TauFornaxResourceHiveDrownedCoreName",
    "Sentient Vitalizer": "TauFornaxResourceSentientVitalizerName",
    "Distilled Lashali": "TauPeritaResourceUncommonName",
    "Hydraulystic Fluid": "TauFornaxResourceHydraulysticFluidName",
    "Lastbloom Signet": "TauFornaxResourceLastbloomSignetName",
    "Universal Amniotika": "TauFornaxResourceUniversalAmniotikaName",
    "Chimeric Distillate": "TauFornaxResourceChimericDistillateName",
}


def _natahgasa_vendor_name() -> str:
    if i18n.uses_tc_pack():
        name = language_term("/Lotus/Language/TauMafia/NatahgasaName")
        if name.resolved_locale == "tc":
            return name.display()
    return ui("natahgasa.vendor")


def natahgasa_item_name(en: str, zh: str) -> str:
    """商店和限时计划共用同一名称，繁中只按英文原名定位官方物品。"""
    if i18n.uses_tc_pack():
        return official_item_display(en, official_en=en or zh)
    return (en or zh) if i18n.is_en() else zh


def fmt_natahgasa_week(
    data: dict, *, stale: bool = False, next_reset: str = ""
) -> tuple[str, list[str]]:
    """娜塔喀萨（Natahgasa）周常商店货单（当周或明确标明的上期过期缓存）。

    输出商品、每包数量、各项材料及消耗、更新时间、下次刷新；
    商品份数（badge_count）、周限购（weekly_limit）与个人剩余（personal_remaining）分开，未知留空。
    """
    from ..natahgasa import offer_label
    from ..rotation_snapshots import natahgasa_items_ok

    S = "　"
    display = DisplayRows("natahgasa")
    items = data.get("items")
    if not isinstance(items, list):
        return fmt_natahgasa_pending(next_reset=next_reset)
    rows: list[str] = []
    for it in items:
        if not natahgasa_items_ok([it])[0]:
            continue
        en = str(it.get("en") or "")
        zh = str(it.get("name") or en or "?")
        nm = offer_label(natahgasa_item_name(en, zh), it)
        limit = it.get("weekly_limit")
        limit_s = (
            ui("natahgasa.weekly_limit", limit=limit)
            if isinstance(limit, int) and not isinstance(limit, bool) and limit > 0
            else ""
        )
        rem = it.get("personal_remaining")
        rem_s = (
            ui("natahgasa.personal_remaining", remaining=rem)
            if isinstance(rem, int) and not isinstance(rem, bool) and rem >= 0
            else ""
        )
        cost_parts: list[str] = []
        for c in it["costs"]:
            c_en = str(c.get("en") or "")
            c_zh = str(c.get("name") or c_en or "?")
            if i18n.uses_tc_pack():
                key = _NATAHGASA_RESOURCE_KEYS.get(c_en)
                c_nm = (
                    language_term(f"/Lotus/Language/TauMafia/{key}", official_en=c_en).display()
                    if key
                    else official_item_display(c_en, official_en=c_en or c_zh)
                )
            elif i18n.is_en():
                c_nm = c_en or c_zh
            else:
                c_nm = c_zh
            c_qty = c.get("qty")
            q_txt = (
                f"{c_qty:,}"
                if isinstance(c_qty, int) and not isinstance(c_qty, bool)
                else str(c_qty)
            )
            cost_parts.append(f"{c_nm} ×{q_txt}")
        rows.append(f"· {nm}{limit_s}{rem_s}{S}{' + '.join(cost_parts)}")
        display.items.append(
            dict(
                key=en or zh,
                offer=nm,
                costs=" + ".join(cost_parts),
                limit=limit_s + rem_s,
                packs=it.get("badge_count"),
                units=it.get("pack_qty"),
                weekly_limit=limit,
                personal_remaining=rem,
                stale=bool(stale),
            )
        )
    if not rows:
        return fmt_natahgasa_pending(next_reset=next_reset)

    head = ui("natahgasa.stale_count" if stale else "natahgasa.count", v1=len(rows))
    obs = str(data.get("observed") or "").strip()
    if obs:
        head += ui("natahgasa.updated", when=obs)
    nxt = next_reset or ("" if stale else (data.get("next_reset") or data.get("expiry") or ""))
    if nxt:
        head += ui("natahgasa.refresh", remaining=_left(countdown(nxt)))
    inventory = ui("natahgasa.stale_inventory" if stale else "natahgasa.inventory")
    note = ui("natahgasa.stale_note" if stale else "natahgasa.snapshot_note")
    lines = [head, inventory, ui("natahgasa.columns"), *rows, note]
    display.intro.extend((head, inventory))
    display.notes.append(note)
    vendor = _natahgasa_vendor_name()
    title = ui("natahgasa.week_title", vendor=vendor) + (
        ui("natahgasa.stale_suffix") if stale else ""
    )
    return (title, display.attach(lines))


def fmt_natahgasa_pending(next_reset: str = "") -> tuple[str, list[str]]:
    """娜塔喀萨周商店等待更新（尚无本地缓存或未获取到本周有效快照）。"""
    head = ui("natahgasa.pending_status")
    if next_reset:
        head += ui("natahgasa.refresh", remaining=_left(countdown(next_reset)))
    vendor = _natahgasa_vendor_name()
    return (
        ui("natahgasa.week_title", vendor=vendor) + ui("natahgasa.pending_suffix"),
        [head, ui("natahgasa.pending_note")],
    )


def rotation_item_name(it: dict) -> str:
    """条目显示名：中文模式 cn 优先；英文模式 en 优先。"""
    if i18n.uses_tc_pack():
        return official_item_display(it.get("en") or "", it.get("cn") or "")
    if i18n.is_en():
        return it.get("en") or it.get("cn") or ""
    return it.get("cn") or it.get("en") or ""


def valence_note(data: dict, window_start) -> str:
    """元素加成快照的说明行（快照落在上一轮时明确标「可能已变」）。"""
    snap = timestamp(data.get("valence_snapshot"))
    if snap is None:
        return ui("rotation.snapshot_unavailable")
    stale = snap < window_start
    if snap >= window_start + timedelta(hours=int(data.get("period_hours", 96))):
        return ui("rotation.snapshot_unavailable")
    when = format_time(snap)
    flag = ui("rotation.snapshot_previous") if stale else ui("rotation.snapshot_current")
    try:
        same = valence_values_stale(data, window_start)
    except Exception:  # noqa: BLE001 - epoch 缺失等：不加标注
        same = False
    if not stale and same:
        # 快照时刻在本轮、数值却与上一轮相同 ⇒ wiki 还没人更新（见 valence_values_stale）
        flag = ui("rotation.snapshot_stale")
    return ui("rotation.snapshot_note", v1=when, v2=flag)
