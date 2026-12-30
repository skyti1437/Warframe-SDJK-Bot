"""物品路径、设计图、组合包和物品名。"""

from __future__ import annotations

import re
from typing import Optional

from .. import i18n
from ..display_values import format_currency
from ..game_terms import language_term, term
from ..ui_messages import ui

from .language import (
    _card_lang_by_tail,
    _clean_lang_text,
    _prettify,
    language_text,
    language_text_zh,
)
from .tables import _load


_STRIP_STORE = re.compile(r"/StoreItems(?=/)", re.I)

# 纯现金资产：/Lotus/StoreItems/Types/PickUps/Credits/50000Credits -> 50000 现金
_CREDIT_PATH = re.compile(r"^(\d[\d,]*)\s*Credits?$", re.I)

# Prime 重生（Varzia）组合包：资产名 MPVBansheePrimeSinglePack -> 语言键
#   /Lotus/Language/PrimePacks/MPVBansheeSinglePackName
# （DE 在语言键里去掉了 "Prime" 中缀，必须显式还原，否则这些包会被整条跳过）
_PRIME_PACK_RE = re.compile(r"^(MPV)(.+?)(Prime)?(SinglePack|DualPack)$")

# DE ExportBundles 的 name 绑定。部分包装路径与语言键分属不同命名空间。
_PRIME_PACK_KEYS = {
    "MPVIctusPrimeSentAccessories": "PrimePacks/MPVIctusPrimeSentinelName",
    "MPVVayasPrimeAccessories": "PrimeStore/MPVVayasPrimeAccessoriesName",
    "MPVAviaPrimeArmorSet": "Primes/MPVPrimeAviaArmorName",
    "MPVVervSentrexSentAccessories": "PrimePacks/MPVVervSentrexSentinelName",
    "PrimeColorPackA": "Bundles/PrimeColorPackAName",
    "MPVIridosArmorSet": "PrimeStore/MPVIridosArmorSetName",
    "MPVVoidTraceBundle": "PrimeStore/MPVVoidTraceBundleName",
}


def _prime_pack_name(path: str) -> Optional[str]:
    tail = (path or "").rstrip("/").rsplit("/", 1)[-1]
    if tail and "/packages/" in path.casefold() and (key := _PRIME_PACK_KEYS.get(tail)):
        if name := language_text_zh(f"/Lotus/Language/{key}"):
            return name
    if not tail.startswith("MPV"):
        return None
    cands = [tail, tail.replace("Prime", "")]
    m = _PRIME_PACK_RE.match(tail)
    if m:
        cands.insert(0, f"{m.group(1)}{m.group(2)}{m.group(4)}")
    keys = [f"/Lotus/Language/PrimePacks/{c}{suf}" for c in cands for suf in ("Name", "")]
    if i18n.is_en():
        hits = [language_term(key) for key in dict.fromkeys(keys)]
        for lang in dict.fromkeys((i18n.current_lang(), "en")):
            if hit := next((hit for hit in hits if hit.resolved_locale == lang), None):
                return _clean_lang_text(hit.text)
        return None
    return next((hit for key in keys if (hit := language_text_zh(key))), None)


# ★ 手工译名补漏：DE 导出表里确实没有的字符串（2026-09-18 起逐条登记）。
#   在已登记的完整资产路径上匹配，对 /StoreItems 前缀变体免疫。
#   放在官方词库之后、英文回退之前 —— DE 将来在导出里补了官方译名，
#   官方值会自动优先，这里的条目自然让位（留着不碍事）。
MANUAL_ITEM_NAMES = {
    # Inaros 之沙任务蓝图：官方任务键 /lotus/types/keys/mummyquest/
    # mummyquestkeychain 译「Inaros 之沙」（name_zh.json），但蓝图本身
    # （MummyQuestKeyBlueprint）不在任何导出表 → 奸商卡曾显示英文原名。
    "mummyquestkeyblueprint": "Inaros 之沙蓝图",
}

# 英文模式的同一批手工名（DE 英文导出同样没有该蓝图条目）
MANUAL_ITEM_NAMES_EN = {
    "mummyquestkeyblueprint": "Sands of Inaros Blueprint",
}


def item_name_opt(path: str) -> Optional[str]:
    """DE 资产路径 -> 中文/英文名；词库无覆盖时返回 None（不编造）。"""
    return item_name_opt_ex(path)[0]


# 「蓝图」类资产：DE 官方词表**只有基名**、没有「…Blueprint」这一条
# （实测 `OrokinCatalystBlueprint` / `OrokinReactorBlueprint` 在本地 36k、
#  zh_ext 7,471、18MB 全量 140,264 三处全查无；`/Lotus/Language/Items/OrokinCatalyst`
#  = 奥罗金催化剂 则是有的）。按维护者 2026-09-27 裁定：官方基名 + 「蓝图」**合成**，
#  并在卡面注脚标明是合成译名 —— 「官方没有的写法 ≠ 不存在的东西」，
#  但也不许把合成结果冒充游戏内原文。
_ITEM_BLUEPRINT_MARK = "Blueprint"

_ITEM_BLUEPRINT_SUFFIX = "蓝图"

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def credits_text(amount: int) -> str:
    """现金数额：``50,000 现金`` / ``50,000 Credits``。"""

    return format_currency("credits", amount)


def _blueprint_synth(path: str) -> Optional[str]:
    """``…Blueprint`` 资产 -> 官方基名 + 「蓝图」；基名拿不到官方中文时返回 None。

    基名查的是**官方语言表**（4 个卡面命名空间 × 尾段归一化），不是资产名表 ——
    资产树是 `/Lotus/Types/Recipes/Components/OrokinCatalyst`，语言键却在
    `/Lotus/Language/Items/OrokinCatalyst`，两边路径对不上，只能按尾段找。
    只接受**官方中文**基名：英文基名（如 `Orokin Catalyst`）拼上「蓝图」是硬编。
    """
    base = path[: -len(_ITEM_BLUEPRINT_MARK)]
    tail = base.rstrip("/").rsplit("/", 1)[-1]
    if not tail:
        return None
    suffix = ui("item.blueprint_suffix")
    _key, zh = _card_lang_by_tail(tail)
    if zh:
        return zh + suffix
    # 语言表没覆盖时再看本地物品词表（中文模式要求是中文；英文模式下官方英文基名即可）
    name = _item_name_raw(base)
    if name and (i18n.is_en() or _CJK_RE.search(name)):
        return name + suffix
    return None


def warframe_blueprint(path: str, *, lookup=True) -> Optional[str]:
    """总图缺键时按同系列部件反查战甲名，兼容带独立子目录的配方。"""
    key = _STRIP_STORE.sub("", path).casefold()
    root = "/lotus/types/recipes/warframerecipes/"
    if not key.startswith(root) or not key.endswith("blueprint"):
        return None
    if lookup and (direct := term(path, "name")).resolved_locale == i18n.current_lang():
        return direct.text
    stem = key[len(root) : -len("blueprint")]
    names = _load("name_zh.json")
    for prefix in (stem, f"{stem}/{stem}"):
        for part, zh, en in (
            ("chassis", "机体", " Chassis"),
            ("helmet", "头部神经光元", " Neuroptics"),
            ("systems", "系统", " Systems"),
        ):
            name = names.get(root + prefix + part + "component", "")
            suffix = en if i18n.is_en() else zh
            if name.endswith(suffix) and (frame := name.removesuffix(suffix).strip()):
                return frame + " " + ui("item.blueprint_suffix").strip()
    return None


def item_name_opt_ex(path: str) -> tuple[Optional[str], bool]:
    """同 :func:`item_name_opt`，另给「是否合成译名（非游戏内原文）」标记。

    调用方（卡面）应在 ``synthetic`` 为真时加注脚说明，别让用户以为是官方文案。
    """
    if not path:
        return (None, False)
    if path.casefold().endswith(_ITEM_BLUEPRINT_MARK.casefold()):
        key = _STRIP_STORE.sub("", path).casefold()
        if key.startswith("/lotus/types/recipes/warframerecipes/"):
            if (direct := term(path, "name")).resolved_locale == i18n.current_lang():
                return direct.text, False
            if name := warframe_blueprint(path, lookup=False):
                return name, True
        if key.startswith("/lotus/language/"):
            resolved = language_term(path)
            return (resolved.text if resolved.resolved_locale else None, False)
        if i18n.is_en():
            if (resolved := term(path, "name")).resolved_locale:
                return (resolved.text, False)
        elif name := official_item_zh(path):
            return (name, False)
        elif (resolved := term(path, "name", "en", official_only=True)).resolved_locale:
            return (resolved.text, False)
        english, _ = language_text(key, exact=True)
        if english and key.startswith("/lotus/types/recipes/"):
            if synth := _blueprint_synth(path):
                return (synth, True)
        if key in (
            "/lotus/types/keys/mummyquestkeyblueprint",
            "/lotus/types/keys/mummyquest/mummyquestkeyblueprint",
        ):
            manual = MANUAL_ITEM_NAMES_EN if i18n.is_en() else MANUAL_ITEM_NAMES
            return (manual[key.rsplit("/", 1)[-1]], False)
        return (english or None, False)
    return (_item_name_raw(path), False)


def official_item_zh(path: str) -> Optional[str]:
    """物品路径 → **官方简中名**（只查官方词表，查不到返回 None，不回落英文 / 美化）。

    两张表、主表优先：``name_zh.json``（DE 官方导出）→ ``name_zh_wfcd.json``
    （WFCD warframe-items 官方 i18n 的补充，只含主表没有的键；新活动资源常先出现在这里，
    如「月华脯」RoadToTauEventResource，2026-10-16 警报实例）。
    """
    if not path:
        return None
    key = path.strip().lower()
    cands = [key]
    # ``/Lotus/StoreItems/Types/...`` 与 ``/Lotus/Types/StoreItems/...`` 两种写法都存在，
    # 而中文词库只收录其中一种。逐个剥掉 ``/StoreItems`` 段（只剥一层 / 全剥）都试一遍，
    # 否则会出现该命中却不命中、退化成英文路径美化的假象。
    if "/storeitems/" in key:
        parts = [p for p in key.split("/") if p]
        for i, seg in enumerate(parts):
            if seg.lower() == "storeitems":
                cands.append("/" + "/".join(parts[:i] + parts[i + 1 :]))
        cands.append(_STRIP_STORE.sub("", key))
    cands = list(dict.fromkeys(cands))
    for tbl in (_load("name_zh.json"), (_load("name_zh_wfcd.json") or {}).get("names") or {}):
        for c in cands:
            if tbl.get(c):
                return tbl[c]
    return None


def _item_name_raw(path: str) -> Optional[str]:
    """官方词库 -> 英文名 -> 路径美化（不含「蓝图」合成）。"""
    if not path:
        return None
    if i18n.is_en() and path.casefold().startswith("/lotus/language/"):
        resolved = language_term(path)
        return resolved.text if resolved.resolved_locale else None
    tail = path.rstrip("/").rsplit("/", 1)[-1]
    m = _CREDIT_PATH.match(tail)
    if cash := _credits_asset(path):
        return cash
    if i18n.is_en():
        resolved = term(path, "name")
        if resolved.resolved_locale == i18n.current_lang():
            return resolved.text
        # 同一组合包可能另有独立的客户端语言键。
        if pack := _prime_pack_name(path):
            return pack
        if resolved.resolved_locale:
            return resolved.text
    else:
        if name := official_item_zh(path):
            return name
        if pack := _prime_pack_name(path):
            return pack
    if m:
        return credits_text(int(m.group(1).replace(",", "")))
    # 内融核心捆包（UncommonFusionBundle 等）变体很多但官方统称「内融核心」
    if tail.lower().endswith("fusionbundle"):
        if i18n.uses_tc_pack():
            return language_term("/Lotus/Language/Game/Marker_FusionBundle").text
        return language_text_zh("/Lotus/Language/Items/FusionBundle") or (
            "Endo" if i18n.is_en() else "内融核心"
        )
    en, _ = language_text(path, exact=i18n.is_en())
    if en:
        m2 = _CREDIT_PATH.match(en)
        if m2:
            return credits_text(int(m2.group(1).replace(",", "")))
        return en
    return None


def item_name(path: str) -> str:
    """DE 资产路径 -> 展示名。多级回退：中文词库 -> 英文名 -> 路径美化。

    worldState 里的路径多是 `/Lotus/StoreItems/...`，而中文词库（name_zh.json，
    取自官方导出）里多为 `/Lotus/Types/...`、`/Lotus/Weapons/...`，
    因此需要剥离 `/StoreItems` 段后重试。
    """
    return item_name_opt(path) or _prettify(path)


def _credits_asset(path, *, alert=False):
    if "/types/pickups/credits/" in path.casefold():
        if match := _CREDIT_PATH.fullmatch(path.rstrip("/").rsplit("/", 1)[-1]):
            amount = int(match[1].replace(",", ""))
            if alert:
                return format_currency("credits", amount, "alert")
            return credits_text(amount)
    return ""
