"""1999 日历、增益、挑战与奖励。"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from .. import i18n
from ..game_terms import language_term, term
from ..ui_messages import ui

from .items import _STRIP_STORE, _credits_asset
from .language import (
    _card_lang_by_tail,
    _challenge_table,
    _clean_lang_text,
    _is_placeholder,
    _prettify,
    language_text,
    language_text_zh,
)
from .nightwave import _bind_script_text, _event_identity, _script_parameters
from .tables import _load_file, path_table_index
from .times import _iso_of


# 1999 日历「增益覆写」条目名 —— **兜底表**（主路径查官方键）。
#
# 旧注释「DE 的简中导出里没有这一批字符串」是**错的**：`/Lotus/Language/1999/`
# 官方有 **716** 键，每条覆写都有 `<尾段>Name`（如
# `/Lotus/Language/1999/MeleeCritChanceName` = 熟能生巧）。以前落英文是因为本地
# 36k 表没收录这个命名空间，不是因为 DE 没给。
#
# 现在主路径 = `/Lotus/Upgrades/Calendar/<尾段>` -> `/Lotus/Language/1999/<尾段>Name`
# -> `<尾段>`（归一化、大小写/分隔符不敏感）；本表降级为**兜底**，
# 且**表内每条都必须与官方值逐字一致**（测试复算）。
#
# ★ 2026-09-27 按官方值订正 **15** 条（原手编与官方不符）：
#   Armor 皮糙肉厚→硬化装甲 ｜ AttackAndMovementSpeedOnCritMelee 一触即散→快刀斩乱麻
#   BlastEveryXShots 爆破狂欢→爆炸派对 ｜ CompanionDamage 坚实后盾→好兄弟
#   CompanionsRadiationChance 友方辐射→辐射支援 ｜ EnergyRestoration 浓缩能量→特浓咖啡
#   EnergyWavesOnCombo 连击冲击波→波动连段 ｜ FinisherChancePerComboMultiplier 连击杀手→杀意连段
#   GasChanceToPrimaryAndSecondary 剧毒射击→毒气弹头 ｜ MagnetStatusPull 引力牵引→吸引力
#   MagnitizeWithinRangeEveryXCasts 磁力威胁→磁场威胁 ｜ OvershieldCap 硬化护盾→硬质化
#   PowerStrengthAndEfficiencyPerEnergySpent 力量压制→能量过载 ｜ PunchToPrimary 穿孔卡→打孔纸带
#   RadiationProcOnTakeDamage 心灵反馈→精神反击
#
# ★ 2026-09-28 §四：**本轮起官方查表已覆盖现行覆写池全部 38 条**（可由
#   `_calendar_upgrade_zh()` 逐条复算，0 未解出）⇒ 本表**仅作离线/查表失败兜底**，
#   新增条目**一律先与官方对拍**再写进来。38 条全表见审核产物
#   `1999取证-20260928/1999覆写池-38条-code与官方简中.md`。
CAL_UPGRADE_CN = {
    "/Lotus/Upgrades/Calendar/MeleeCritChance": "熟能生巧",
    "/Lotus/Upgrades/Calendar/EnergyOrbToAbilityRange": "极限拓展",
    "/Lotus/Upgrades/Calendar/HealingEffects": "应急特效药",
    "/Lotus/Upgrades/Calendar/OrbsDuplicateOnPickup": "靶向治疗",
    "/Lotus/Upgrades/Calendar/RefundBulletOnStatusProc": "随意开火",
    "/Lotus/Upgrades/Calendar/SharedFreeAbilityEveryXCasts": "有福同享",
    "/Lotus/Upgrades/Calendar/MeleeAttackSpeed": "毫不留情",
    "/Lotus/Upgrades/Calendar/AbilityStrength": "力量飙升",
    "/Lotus/Upgrades/Calendar/MagazineCapacity": "重型弹匣",
    "/Lotus/Upgrades/Calendar/ElectricStatusDamageAndChance": "瓶装闪电",
    "/Lotus/Upgrades/Calendar/CompanionsBuffNearbyPlayer": "人多势众",
    "/Lotus/Upgrades/Calendar/GenerateOmniOrbsOnWeakKill": "强制输血",
    "/Lotus/Upgrades/Calendar/Armor": "硬化装甲",
    "/Lotus/Upgrades/Calendar/AttackAndMovementSpeedOnCritMelee": "快刀斩乱麻",
    "/Lotus/Upgrades/Calendar/BlastEveryXShots": "爆炸派对",
    "/Lotus/Upgrades/Calendar/CompanionDamage": "好兄弟",
    "/Lotus/Upgrades/Calendar/CompanionsRadiationChance": "辐射支援",
    "/Lotus/Upgrades/Calendar/EnergyRestoration": "特浓咖啡",
    "/Lotus/Upgrades/Calendar/EnergyWavesOnCombo": "波动连段",
    "/Lotus/Upgrades/Calendar/FinisherChancePerComboMultiplier": "杀意连段",
    "/Lotus/Upgrades/Calendar/GasChanceToPrimaryAndSecondary": "毒气弹头",
    "/Lotus/Upgrades/Calendar/MagnetStatusPull": "吸引力",
    "/Lotus/Upgrades/Calendar/MagnitizeWithinRangeEveryXCasts": "磁场威胁",
    "/Lotus/Upgrades/Calendar/OvershieldCap": "硬质化",
    "/Lotus/Upgrades/Calendar/PowerStrengthAndEfficiencyPerEnergySpent": "能量过载",
    "/Lotus/Upgrades/Calendar/PunchToPrimary": "打孔纸带",
    "/Lotus/Upgrades/Calendar/RadiationProcOnTakeDamage": "精神反击",
    # —— 手编表原先漏掉的 4 条（本期线上/常见轮换里出过，官方键都在）——
    "/Lotus/Upgrades/Calendar/RadialJavelinOnHeavy": "重型标枪",
    "/Lotus/Upgrades/Calendar/ElectricalDamageOnBulletJump": "电能飞跃",
    "/Lotus/Upgrades/Calendar/MeleeSlideFowardMomentumOnEnemyHit": "斩筋断骨",
    "/Lotus/Upgrades/Calendar/StatusChancePerAmmoSpent": "累积弹匣",
}

# 资产尾段 -> 语言键尾（DE 在键里插/改了词，靠算法推不出来，只能登记）。
_CAL_TAIL_ALIAS = {
    # ResourceDropChance3Day -> ResourceDropChance**Booster**ThreeDay（键里多了 Booster）
    "ResourceDropChance3Day": "ResourceDropChanceBoosterThreeDay",
}

# 可剥的资产后缀（剥掉再试，用于「蓝图」类：OrokinReactorBlueprint -> OrokinReactor）
_CAL_TAIL_STRIP = ("StoreItem", "Blueprint", "Bundle", "Pack")

# 「蓝图」类资产：官方只有基名（无「蓝图」键）时的**合成译名**后缀
_CAL_BLUEPRINT_SUFFIX = "蓝图"

_CAL_BLUEPRINT_MARK = "Blueprint"

# 日历奖励的**合成译名**登记（官方简中无键、但游戏语境有确定官方称谓）。
# · CalendarRivenPack：1999/Items/Bundles 等命名空间 × Name/空/Desc 后缀探测**全空**
#   （2026-09-29 实测）；EN 侧官方名就是「Riven」。U38 更新说明官方中文称其为
#   「裂罅 Mod」（原文「裂罅 Mod——选择后有机会获得以下类型之一」）⇒ 采纳该措辞，
#   走合成注脚自曝（与「蓝图」同机制；沃沃同类卡直接显示「裂罅」，无出处标注）。
_CAL_REWARD_SYNTH = {"CalendarRivenPack": "裂罅 Mod"}


def _cal_reward_tails(tail: str) -> list[tuple[str, bool]]:
    """资产尾段 -> 候选语言键尾 ``[(键尾, 是否「蓝图」剥壳)…]``（顺序即优先级）。

    三类变形可叠加（所以按深度递归展开）：
      · ``3Day`` -> ``ThreeDay``（DE 语言键里写全称）
      · 剥资产后缀 ``StoreItem`` / ``Blueprint`` / ``Bundle`` / ``Pack``
      · 词形别名（见 :data:`_CAL_TAIL_ALIAS`；例：剥掉 StoreItem 之后的
        ``ResourceDropChance3Day`` 才对得上键尾 ``ResourceDropChanceBoosterThreeDay``）
    """
    order: list[tuple[str, bool]] = []

    def _push(cand: str, is_bp: bool) -> None:
        if cand and all(c != cand for c, _ in order):
            order.append((cand, is_bp))

    def _expand(cand: str, is_bp: bool, depth: int = 0) -> None:
        _push(cand, is_bp)
        if depth >= 3 or not cand:
            return
        if re.search(r"3Day", cand, re.I):
            _expand(re.sub(r"3Day", "ThreeDay", cand, flags=re.I), is_bp, depth + 1)
        alias = _CAL_TAIL_ALIAS.get(cand)
        if alias:
            _expand(alias, is_bp, depth + 1)
        for suf in _CAL_TAIL_STRIP:
            if cand.endswith(suf) and len(cand) > len(suf):
                _expand(cand[: -len(suf)], is_bp or suf == _CAL_BLUEPRINT_MARK, depth + 1)

    _expand(tail, False)
    return order


def _calendar_reward_name(path: str) -> tuple[str, bool]:
    """日历奖励资产路径 -> ``(中文, 是否合成译名)``。

    主路径：尾段（含 `3Day`→`ThreeDay`、剥 `StoreItem`/`Blueprint`/`Bundle`/`Pack`、
    别名表）× 4 个命名空间 × 3 个后缀，全部拼成**完整路径**查官方简中。

    两个**合成**分支（官方无键，但同族有官方格式范例，注脚会标明）：
      · `…Blueprint` 且只查到基名 ⇒ 基名 + 「蓝图」
        （例：`OrokinReactorBlueprint` 官方只有 `/Lotus/Language/Items/OrokinReactor`
          = 奥罗金反应堆 ⇒ 奥罗金反应堆蓝图）
      · `…FusionBundle` 的官方英文名形如 `6,000 Endo` ⇒ `6000 内融核心`
        （格式照同族官方值 `DuviriCircuitSteelPathSilverFusionBundle` = 4000 内融核心：
          数字裸写、无千分位、无空格）
    """
    if not path:
        return ("", False)
    if cash := _credits_asset(path):
        return cash, False
    if i18n.uses_tc_pack():
        en, _ = language_text(path)
        en_clean = (en or "").strip()
        tail_low = path.rstrip("/").rsplit("/", 1)[-1].lower()
        result = term(path, "name", official_en=en_clean)
        if tail_low == "calendarrivenpack" and result.resolved_locale != i18n.current_lang():
            return language_term(
                "/Lotus/Language/Omega/OmegaGenericMod", official_en="Riven Mod"
            ).text, True
        if m := re.match(r"^([\d,]+)\s+Endo$", en_clean, re.I):
            if tail_low.endswith("fusionbundle"):
                endo = language_term("/Lotus/Language/Game/Marker_FusionBundle").text
                return (f"{m.group(1)} {endo}", True)
        if m := re.match(r"^([\d,]+)\s+Credits?$", en_clean, re.I):
            return (f"{m.group(1)} {ui('baro.credits')}", False)
        if m := re.match(r"^([\d,]+)\s+Kuva$", en_clean, re.I):
            kuva = language_term("/Lotus/Language/Items/Kuva").text
            return (f"{m.group(1)} {kuva}", False)
        return result.text, bool(result.related_source_keys)
    if (
        _STRIP_STORE.sub("", path).casefold()
        == "/lotus/types/recipes/components/formaaurablueprint"
    ):
        # DE 38.5 更新说明直接给出日历奖励的新名字，世界状态沿用旧资产路径。
        return (("Omni Forma Blueprint" if i18n.is_en() else "全能 Forma 蓝图"), False)
    tail = path.rstrip("/").rsplit("/", 1)[-1]
    if not tail:
        return ("", False)
    for cand, is_bp in _cal_reward_tails(tail):
        _key, zh = _card_lang_by_tail(cand)
        if zh:
            zh = _clean_lang_text(zh)
            if is_bp:
                return (zh + (" Blueprint" if i18n.is_en() else _CAL_BLUEPRINT_SUFFIX), True)
            return (zh, False)
        synth = None if i18n.is_en() else _CAL_REWARD_SYNTH.get(cand)
        if synth:
            return (synth, True)
    # 内融核心捆包：官方只给英文 `6,000 Endo`，按同族官方格式合成
    en, _desc = language_text(path)
    m = re.match(r"^\s*([\d,]+)\s+Endo\s*$", en or "", re.I)
    if m and tail.lower().endswith("fusionbundle"):
        if i18n.is_en():
            return (en.strip(), False)  # 官方英文原文即可
        return (f"{int(m.group(1).replace(',', ''))} 内融核心", True)
    return (en or "", False)


def _calendar_upgrade_zh(ref: str) -> str:
    """按覆写的同尾段语言键取当前语言名称。"""
    if not ref:
        return ""
    tail = ref.rstrip("/").rsplit("/", 1)[-1]
    key = "/Lotus/Language/1999/" + tail.removesuffix("Name")
    return language_text_zh(key + "Name") or language_text_zh(key)


def _calendar_upgrade_desc(ref: str) -> str:
    """取日历覆写在当前语言下的同键描述。"""
    if not ref:
        return ""
    tail = ref.rstrip("/").rsplit("/", 1)[-1].removesuffix("Name")
    key = f"/Lotus/Language/1999/{tail}"
    if i18n.uses_tc_pack():
        for suffix in ("Desc", "HUDDesc"):
            result = language_term(key + suffix)
            if result.resolved_locale == "tc":
                return _cal_desc_clean(result.text)
        return ""
    return _cal_desc_clean(language_text_zh(key + "Desc"))


_CAL_UPGRADE_PREFIX = "/Lotus/Upgrades/Calendar/"

_CAL_LANGUAGE_PREFIX = "/Lotus/Language/1999/"


@path_table_index("languages.json", "languages_en.json", "languages_zh.json", "zh_ext.json")
def _calendar_upgrade_refs_by_en(legacy, en, zh, zh_ext) -> dict[str, str]:
    """按官方英文标题反查覆写资产，兼容社区的旧标题和美化资产名。"""
    refs: dict[str, set[str]] = {}
    for ref, entry in (legacy or {}).items():
        if ref.startswith(_CAL_UPGRADE_PREFIX) and isinstance(entry, dict):
            name = entry.get("value")
            if name and not _is_placeholder(name):
                refs.setdefault(name.strip().casefold(), set()).add(ref)
    asset_refs = set(CAL_UPGRADE_CN)
    for table, english in ((en, True), (zh, False), (zh_ext, False)):
        for key, value in (table or {}).items():
            if not (key.startswith(_CAL_LANGUAGE_PREFIX) and key.endswith("Name")):
                continue
            ref = _CAL_UPGRADE_PREFIX + key.removeprefix(_CAL_LANGUAGE_PREFIX).removesuffix("Name")
            asset_refs.add(ref)
            if english and isinstance(value, dict):
                value = value.get("value")
            if english and isinstance(value, str) and value.strip() and not _is_placeholder(value):
                refs.setdefault(value.strip().casefold(), set()).add(ref)
    # 2026-11-11 同一天同一顺序的 DE/社区事件，社区仍下发旧标题及 [PH] 描述。
    refs.setdefault("energy orbs grant shield", set()).add(
        _CAL_UPGRADE_PREFIX + "EnergyOrbsGrantShield"
    )
    asset_names: dict[str, set[str]] = {}
    for ref in asset_refs:
        asset_names.setdefault(_prettify(ref).casefold(), set()).add(ref)
    for name, keys in asset_names.items():
        refs.setdefault(name, keys)
    return {name: next(iter(keys)) for name, keys in refs.items() if len(keys) == 1}


def _calendar_upgrade_event(
    ref: str, name: str = "", desc: str = "", *, source="de", parameters=None
) -> tuple[dict, bool]:
    params = parameters or {}
    key = _CAL_LANGUAGE_PREFIX + ref.rsplit("/", 1)[-1].removesuffix("Name") if ref else ""
    title_key = description_key = ""
    if i18n.uses_tc_pack():

        def resolve(suffixes):
            candidates = [
                (key + suffix, term(key + suffix, "text", parameters=params))
                for suffix in suffixes
                if key
            ]
            return next(
                (
                    (candidate, result.text)
                    for locale in ("tc", "en")
                    for candidate, result in candidates
                    if result.resolved_locale == locale
                ),
                ("", ""),
            )

        title_key, localized = resolve(("Name", ""))
        description_key, localized_desc = resolve(("Desc", "HUDDesc"))
    else:
        localized = _calendar_upgrade_zh(ref)
        localized_desc = _calendar_upgrade_desc(ref)
        if localized:
            title_key = key + "Name" if language_text_zh(key + "Name") else key
        if localized_desc:
            description_key = key + "Desc"
        if not localized and not i18n.is_en():
            localized = CAL_UPGRADE_CN.get(ref, "")
    legacy_name, legacy_desc = language_text(ref)
    source_name = next((v for v in (legacy_name, name) if v and not _is_placeholder(v)), "")
    source_desc = next((v for v in (legacy_desc, desc) if v and not _is_placeholder(v)), "")
    display_name = localized or _clean_lang_text(source_name) or _prettify(ref) or "?"
    description = _cal_desc_clean(_bind_script_text(localized_desc or source_desc, params))
    return (
        {
            "type": "UPGRADE",
            "name": display_name,
            "desc": description,
            "title_source": "client" if localized or legacy_name else source if name else "asset",
            "desc_source": ("client" if localized_desc or legacy_desc else source)
            if description
            else "",
            "description_key": description_key or (key + "Desc" if key else ""),
            **_event_identity(source, ref, title_key or (key + "Name" if key else ""), params),
        },
        not localized and (i18n.uses_tc_pack() or not i18n.is_en() or not source_name),
    )


def _calendar_challenge_event(ref, key, row, source):
    english = (_load_file("challenges_en.json") or {}).get(ref) or {}
    original_name = row.get("title") or english.get("name") or ""
    original_desc = row.get("description") or english.get("desc") or ""
    key = key or _calendar_challenge_key_by_en().get(original_name.strip().casefold(), "")
    params = _script_parameters(row)
    count = row.get("count", english.get("count"))
    if count is None and source == "community":
        match = re.search(r"\d[\d,]*", original_desc)
        if match:
            count = int(match[0].replace(",", ""))
    if count is not None:
        params.setdefault("COUNT", count)
    if not ref and key:
        ref = _calendar_challenge_asset(original_name, params.get("COUNT"))
    desc_key = key.removesuffix("_Name") + "_Description" if key else ""
    name = desc = ""
    if i18n.uses_tc_pack():
        title = term(f"challenge:{ref}", "name", parameters=params) if ref else language_term(key)
        body = (
            term(f"challenge:{ref}", "desc", parameters=params)
            if ref
            else term(desc_key, "text", parameters=params)
            if desc_key
            else None
        )
        if title.resolved_locale:
            name = title.text
        if body and body.resolved_locale:
            desc = body.text
    elif ref:
        meta = _challenge_table().get(ref) or {}
        name, desc = meta.get("name") or "", meta.get("desc") or ""
    elif key and not i18n.is_en():
        name, desc = language_text_zh(key), language_text_zh(desc_key)
    return {
        "type": "CHALLENGE",
        "name": name
        or original_name
        or language_text_zh(ref)
        or language_text(ref)[0]
        or _prettify(ref)
        or "?",
        "desc": desc or original_desc,
        "count": params.get("COUNT"),
        "title_source": "client" if name or english.get("name") else source,
        "desc_source": "client" if desc or english.get("desc") else source if original_desc else "",
        "description_key": desc_key,
        **_event_identity(source, ref, key, params),
    }


@path_table_index("challenges_en.json")
def _calendar_challenge_assets_by_name(table):
    identities = {}
    for path, row in table.items():
        if "/Calendar1999/" in path and row.get("name") and row.get("count") is not None:
            key = row["name"].strip().casefold(), row["count"]
            identities.setdefault(key, []).append(path)
    return identities


def _calendar_challenge_asset(name, count):
    paths = _calendar_challenge_assets_by_name().get((name.strip().casefold(), count)) or []
    return paths[0] if len(paths) == 1 else ""


# 覆写描述里的**纯字母变量槽**（`|CONDITION|` 等）：无官方可填值 ⇒ 按
# 2026-09-24「读顺优先」口径删除（与 `_clean_lang_text` 的 COLOR/数字槽同层清洗；
# 该函数刻意不含纯字母槽以保护 `|COUNT|` 填数链，故这里单独补一层）。
_SOFT_SLOT_RE = re.compile(r"\|[A-Za-z_]{1,24}\|")


def _cal_desc_clean(s: str) -> str:
    """覆写描述上卡清洗：剥标记 → 删纯字母变量槽 → 槽位剥掉后的空格/标点收尾。"""
    s = _clean_lang_text(s)
    s = _SOFT_SLOT_RE.sub("", s)
    s = re.sub(r"\s+([，。；、）%])", r"\1", s)
    # ★ 2026-10-11：剥掉 <DT_RADIATION> 这类标记后，官方原文里紧挨标记的空格会留在
    #   中文之间（「、 5 米范围的 辐射爆炸」「和 电击异常」）。只删「中文/中文标点 与 中文」
    #   之间以及「中文标点 与 数字」之间的空格；「250 伤害」这种数字+单位空格是官方写法，保留。
    s = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", s)
    s = re.sub(r"(?<=[，。；、：（])\s+", "", s)
    return " ".join(s.split())


def _parse_calendar(entry: dict, now_ms: int) -> dict:
    """1999 日历：season 窗口 + 事件表（day N 对应 1999-01-01+(N-1)，与 wfcd 对齐）。

    三类事件的中文都走**官方简中**：
      · CET_CHALLENGE 资产路径 -> (ExportChallenges) -> /Lotus/Language/1999Challenges/*
      · CET_REWARD    资产路径 -> 4 个命名空间 × 尾段变形（见 :func:`_calendar_reward_name`）
      · CET_UPGRADE   资产路径 -> /Lotus/Language/1999/<尾段>Name
        （`/Lotus/Language/1999/` 官方 **716** 键，覆写名都在 —— 旧注释说
          「DE 未在简中导出这些升级名」是错的）
    三类都没有官方键时，卡面留英文 + 注脚（不硬编）。
    """
    if not entry:
        return {}
    days = []
    synthesized: list[str] = []
    no_key: list[str] = []
    for day in entry.get("Days") or []:
        num = day.get("day")
        if num is None:
            continue
        date1999 = datetime(1999, 1, 1, tzinfo=timezone.utc) + timedelta(days=num - 1)
        events = []
        for ev in day.get("events") or []:
            kind = ev.get("type", "")
            if kind == "CET_REWARD":
                ref = ev.get("reward", "")
                name, synth = _calendar_reward_name(ref)
                if not name:
                    name = _prettify(ref)
                    no_key.append(ref.rstrip("/").rsplit("/", 1)[-1])
                elif synth:
                    synthesized.append(name)
                events.append(
                    {"type": "REWARD", "name": name, "ref": ref, **_event_identity("de", ref)}
                )
            elif kind == "CET_CHALLENGE":
                ref = ev.get("challenge", "")
                events.append(
                    _calendar_challenge_event(ref, ev.get("language_key") or "", ev, "de")
                )
            elif kind == "CET_UPGRADE":
                upgrade, fallback = _calendar_upgrade_event(
                    ev.get("upgrade") or "", parameters=_script_parameters(ev)
                )
                if fallback:
                    no_key.append(upgrade["name"])
                events.append(upgrade)
        days.append({"day": num, "date": date1999.date().isoformat(), "events": events})
    return {
        "season": entry.get("Season"),
        "yearIteration": entry.get("YearIteration"),
        "start": _iso_of(entry, "Activation"),
        "expiry": _iso_of(entry, "Expiry"),
        "days": days,
        # 供卡面加注脚：合成译名（官方无键但照同族格式产出）与无键项
        "synthesized": sorted(set(synthesized)),
        "noKey": sorted(set(no_key)),
    }


@path_table_index("languages_en.json")
def _calendar_challenge_key_by_en(table) -> dict[str, str]:
    """日历挑战英文标题（小写）→ ``/Lotus/Language/1999Challenges/*_Name`` 键。

    只给 DE 后备（社区 warframestat）路径用：它的日历只有英文标题、没有资产路径。
    只为 1999Challenges 命名空间建立反查，共用已加载的英文表。
    """
    out: dict[str, str] = {}
    for key, rec in table.items():
        if not (isinstance(key, str) and "/1999Challenges/" in key and key.endswith("_Name")):
            continue
        val = rec.get("value") if isinstance(rec, dict) else rec
        if isinstance(val, str) and val.strip():
            out.setdefault(val.strip().lower(), key)
    return out


_COMMUNITY_CAL_TYPE = {"to do": "CHALLENGE", "big prize!": "REWARD", "override": "UPGRADE"}


def community_calendar(data: dict) -> dict:
    """社区 warframestat 的日历 → 与 :func:`_parse_calendar` 相同的内部结构。

    warframestat 的事件类型是 ``To Do`` / ``Big Prize!`` / ``Override``，名字在
    ``challenge.title`` / ``reward`` / ``upgrade.title`` 里，且不论请求语言都给英文。
    中文模式下挑战按英文标题反查词表。奖励优先按资产路径查词表。
    覆写优先匹配已知资产，标题无法匹配时保留上游可用原文。
    """
    days = []
    synthesized: set[str] = set()
    no_key: set[str] = set()
    has_source_events = False
    for day in data.get("days") or []:
        raw_date = str(day.get("date") or "")[:10]
        try:
            num = datetime.fromisoformat(raw_date).timetuple().tm_yday
        except ValueError:
            num = None
        events = []
        for ev in day.get("events") or []:
            has_source_events = True
            raw_kind = str(ev.get("type") or "").strip().casefold()
            kind = _COMMUNITY_CAL_TYPE.get(raw_kind, raw_kind.removeprefix("cet_").upper())
            if kind not in ("CHALLENGE", "REWARD", "UPGRADE"):
                if ev.get("challenge"):
                    kind = "CHALLENGE"
                elif ev.get("upgrade"):
                    kind = "UPGRADE"
                elif ev.get("reward") or ev.get("uniqueName"):
                    kind = "REWARD"
            if kind == "REWARD":
                reward = str(ev.get("reward") or "")
                ref = str(ev.get("uniqueName") or "")
                if not reward and not ref:
                    continue
                name, synth = _calendar_reward_name(ref)
                if synth:
                    synthesized.add(name)
                events.append(
                    {
                        "type": "REWARD",
                        "name": name or reward or _prettify(ref),
                        "ref": ref,
                        **_event_identity("community", ref),
                    }
                )
            elif kind == "CHALLENGE":
                ch = ev.get("challenge") or {}
                ref = ch.get("asset_id") or ch.get("uniqueName") or ev.get("asset_id") or ""
                if not ref and not (ch.get("title") or ch.get("description")):
                    continue
                key = ch.get("language_key") or ev.get("language_key") or ""
                params = _script_parameters(ev) | _script_parameters(ch)
                events.append(
                    _calendar_challenge_event(ref, key, dict(ch, parameters=params), "community")
                )
            elif kind == "UPGRADE":
                up = ev.get("upgrade") or {}
                name = str(up.get("title") or "")
                desc = str(up.get("description") or "")
                ref = up.get("asset_id") or up.get("uniqueName") or ev.get("asset_id") or ""
                if not ref and not name and not desc:
                    continue
                ref = ref or _calendar_upgrade_refs_by_en().get(name.strip().casefold(), "")
                upgrade, fallback = _calendar_upgrade_event(
                    ref,
                    name,
                    desc,
                    source="community",
                    parameters=_script_parameters(ev) | _script_parameters(up),
                )
                if fallback:
                    no_key.add(upgrade["name"])
                events.append(upgrade)
        days.append({"day": num, "date": raw_date, "events": events})
    if has_source_events and not any(day["events"] for day in days):
        raise ValueError("社区日历的事件类型无法识别")
    season = str(data.get("season") or "")
    if season and not season.startswith("CST_"):
        season = "CST_" + season.upper()
    return {
        "season": season,
        "yearIteration": data.get("yearIteration"),
        "start": data.get("activation"),
        "expiry": data.get("expiry"),
        "days": days,
        "synthesized": sorted(synthesized),
        "noKey": sorted(no_key),
    }
