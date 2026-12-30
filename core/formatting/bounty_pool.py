"""赏金奖池、译名查找与轮换档位。"""

from __future__ import annotations

import json
import re
import threading
from typing import Iterable, Optional

from .. import de_worldstate, drops, i18n, paths
from ..display_values import tier_cn
from ..game_terms import language_term, tc_name_matches, term
from ..ui_messages import ui
from ..worldstate.tiers import STORM_TIERS, TIER_CN

from .bounty_names import _BOUNTY_LABEL_EN


_POOL_EN_REV: Optional[dict] = None

_POOL_EN_LOCK = threading.Lock()

# DE 英文掉落表原文（https://www.warframe.com/droptables）。旧奖励池使用的别名、
# 省略的蓝图部件字段不能仅凭语言键精确命中；这里保留官方掉落行的名称。
_POOL_FIXED_EN = {
    "内融核心": "Endo",
    "现金匣": "Credits Cache",
    "Orokin定向矩阵装置": "Orokin Orientation Matrix",
    "Orokin弹道矩阵装置": "Orokin Ballistics Matrix",
    "Orokin战意矩阵装置": "Orokin Animus Matrix",
    "侦察者蓝图": "Reconifex Blueprint",
    "加密的日记碎片": "Encrypted Journal Fragment",
    "史度巴蓝图": "Stubba Blueprint",
    "告达环形装置": "Calda Toroid",
    "夜灵晶体蓝图": "Eidolon Lens Blueprint",
    "夜语者77蓝图": "Vesper 77 Blueprint",
    "夸塔克蓝图": "Quartakk Blueprint",
    "威震武扇蓝图": "Quassus Blueprint",
    "孢丝感染枪蓝图": "Sporothrix Blueprint",
    "弗拉克斯亡魂蓝图": "Furax Wraith Blueprint",
    "提帕瘤": "Tepa Nodule",
    "暮斩蓝图": "Hespar Blueprint",
    "电幻步枪蓝图": "Alternox Blueprint",
    "疆南星刺蓝图": "Arum Spinosa Blueprint",
    "索拉环形装置": "Sola Toroid",
    "维加环形装置": "Vega Toroid",
    "蕈菇枪托蓝图": "Arbucep Stock Blueprint",
    "蕈菇枪机蓝图": "Arbucep Receiver Blueprint",
    "蕈菇枪管蓝图": "Arbucep Barrel Blueprint",
    "蕈菇蓝图": "Arbucep Blueprint",
    "蝰首骨妖蓝图": "Verdilac Blueprint",
    "赤炎流星蓝图": "Nepheri Blueprint",
    "辐光弩炮蓝图": "Mandonel Blueprint",
    "雷霆暴君蓝图": "Korumm Blueprint",
    "风鸣蓝图": "Aeolak Blueprint",
    "通用羊水": "Universal Amniotika",
    "液压流体": "Hydraulystic Fluid",
    "终绽图章": "Lastbloom Signet",
    "熔城联盟 J 牌": "Fornax Alliance Jack Card",
    "熔城联盟 Q 牌": "Fornax Alliance Queen Card",
    "熔城联盟 K 牌": "Fornax Alliance King Card",
    "熔城联盟 A 牌": "Fornax Alliance Ace Card",
    "嵌合蒸馏液": "Chimeric Distillate",
    "筹码": "Chips",
    "阿耶檀识 Ayr 塑像": "Ayatan Ayr Sculpture",
    "阿耶檀识 Piv 塑像": "Ayatan Piv Sculpture",
    "阿耶檀识 Orta 塑像": "Ayatan Orta Sculpture",
    "Brysko系统蓝图": "Brysko Systems Blueprint",
    "Brysko机体蓝图": "Brysko Chassis Blueprint",
    "Brysko头部神经光元蓝图": "Brysko Neuroptics Blueprint",
}

_POOL_RELIC_TIER_EN = {TIER_CN[tier]: tier for tier in STORM_TIERS.values()}


def _pool_name_key(name: str) -> str:
    return re.sub(r"[\s·・]", "", name).casefold()


def _pool_en_rev() -> dict:
    """按同一官方键取英文名；兼容奖励池省略空格和间隔号的写法。"""
    global _POOL_EN_REV
    if _POOL_EN_REV is None:
        with _POOL_EN_LOCK:
            if _POOL_EN_REV is None:
                _POOL_EN_REV = _build_pool_en_rev()
    return _POOL_EN_REV


def _build_pool_en_rev(load_table=None) -> dict:
    if load_table is None:
        load_table = de_worldstate._load_file
    names = {}
    for zh_file, en_file in (
        ("name_zh.json", "name_en.json"),
        ("languages_zh.json", "languages_en.json"),
    ):
        en_table = load_table(en_file)
        for key, zh_name in load_table(zh_file).items():
            en_name = en_table.get(key)
            if isinstance(zh_name, str) and isinstance(en_name, str) and en_name:
                norm = _pool_name_key(zh_name)
                if names.setdefault(norm, en_name) != en_name:
                    names[norm] = None  # 歧义一旦出现，后续同名项不能恢复它
    for norm in [norm for norm, english in names.items() if english is None]:
        del names[norm]
    return names


def _pool_name_en(name: str, *, reverse=None) -> str:
    """赏金奖励池的单个中文名 → 英文；表里查不到的原样保留（不猜）。"""
    name = name.strip()
    if name in _POOL_FIXED_EN:
        return _POOL_FIXED_EN[name]
    m = re.match(r"^(古纪|前纪|中纪|后纪)\s+(\S+)\s+遗物(（光辉）)?$", name)
    if m:
        return f"{_POOL_RELIC_TIER_EN[m.group(1)]} {m.group(2)} Relic" + (
            " (Radiant)" if m.group(3) else ""
        )
    if reverse is None:
        reverse = _pool_en_rev()
    return reverse.get(_pool_name_key(name), name)


_BOUNTY_TC_EN_HINT = {
    "“混乱”残留物": "Fass Residue",
    "提帕瘤": "Tepa Nodule",
    "Nokko蓝图": "Nokko Blueprint",
    "Nokko头部神经光元蓝图": "Nokko Neuroptics Blueprint",
    "Nokko机体蓝图": "Nokko Chassis Blueprint",
    "Nokko系统蓝图": "Nokko Systems Blueprint",
}


def _tc_exact_by_english(english: str) -> str:
    """在当前 TC 语言包中按精确官方英文名查唯一官方繁中译名。"""
    view = i18n.locale_view("tc")
    if not view or not view.term_values or not english:
        return ""
    want = english.casefold().strip()
    hits = {tc for _, tc, en in tc_name_matches(english) if en.casefold() == want and tc}
    if len(hits) == 1:
        return next(iter(hits))
    # 资产表未绑定时再按官方语言值表精确反查唯一译名（如 Orokin 矩阵、环形装置、残留物）
    val_hits = {
        row[0]
        for row in view.term_values.values()
        if isinstance(row[0], str)
        and row[0]
        and isinstance(row[2], str)
        and row[2].casefold() == want
    }
    return next(iter(val_hits)) if len(val_hits) == 1 else ""


def _bounty_reward_tc(name: str) -> str:
    if name == "内融核心":
        return language_term("/Lotus/Language/Game/Marker_FusionBundle").text
    if match := re.fullmatch(r"([\d,]+) 现金匣", name):
        amount = match[1].replace(",", "")
        for key in (
            "/Lotus/Language/Items/" + amount + "CreditsName",
            "/Lotus/Language/Currency/" + amount + "Credits",
        ):
            res = language_term(key)
            if res.resolved_locale:
                return res.text
        return ui("term.missing")
    if match := re.fullmatch(r"(古纪|前纪|中纪|后纪)\s+(\S+)\s+遗物(（光辉）)?", name):
        display = tier_cn(_POOL_RELIC_TIER_EN[match[1]]) + " " + match[2]
        return ui("bounty.radiant_relic", relic=display) if match[3] else display
    identity = drops.legacy_bounty_id(name)
    for key, field in (("language_key", "text"), ("asset", "name")):
        if (entity := identity.get(key)) and (result := term(entity, field)).resolved_locale:
            return result.text
    english = identity.get("official_en") or _BOUNTY_TC_EN_HINT.get(name) or _pool_name_en(name)
    if english and english != name:
        res = term("asset:bounty/reward/" + english.casefold(), "name")
        if res.resolved_locale:
            return res.text
        if tc_exact := _tc_exact_by_english(english):
            return tc_exact
        if english.endswith(" Blueprint"):
            base_en = english[:-10].strip()
            if tc_base := _tc_exact_by_english(base_en):
                bp = language_term(
                    "/Lotus/Language/Items/BlueprintAndItem",
                    parameters={"ITEM": tc_base},
                )
                if bp.resolved_locale:
                    return bp.text
    return ui("term.missing")


def _bounty_reward_name(name):
    if not i18n.is_en():
        return name
    if i18n.uses_tc_pack():
        return _bounty_reward_tc(name)
    legacy = _pool_name_en(name)
    identity = drops.legacy_bounty_id(name)
    if i18n.locale_view():
        for key, field in (("language_key", "text"), ("asset", "name")):
            entity = identity.get(key)
            if entity and (result := term(entity, field)).resolved_locale == i18n.current_lang():
                return result.text
    return identity.get("official_en") or legacy


def _compact_pool_qty(qty_text: str) -> str:
    try:
        amount = int(qty_text.replace(",", ""))
    except ValueError:
        return qty_text
    if amount < 10000:
        return qty_text
    if i18n.locale_spec().formatting.currency == "compact-wan" or not i18n.is_en():
        value = f"{amount / 10000:.1f}".rstrip("0").rstrip(".")
        return ui("currency.qty_wan", amount=value)
    value = f"{amount / 1000:.1f}".rstrip("0").rstrip(".")
    return ui("currency.qty_k", amount=value)


def _pool_token_en(tok: str) -> str:
    mark = tok[0] if tok[:1] in ("★", "▣") else ""
    body = tok[len(mark) :].strip()
    if m := re.match(r"^([\d,]+)\s*[×x]\s*(.+)$", body):
        return f"{mark}{_compact_pool_qty(m[1])} × {_bounty_reward_name(m[2])}"
    if m := re.match(r"^([\d,]+)\s+(\S+?)(\s*×\d+)?$", body):
        if i18n.uses_tc_pack() and m[2] == "现金匣":
            return mark + _bounty_reward_tc(f"{m[1]} {m[2]}")
        return f"{mark}{m[1]} {_bounty_reward_name(m[2])}{m[3] or ''}"
    return mark + _bounty_reward_name(body)


def _pool_token_disp(tok: str) -> str:
    if i18n.is_en():
        return _pool_token_en(tok)
    mark = tok[0] if tok[:1] in ("★", "▣") else ""
    body = tok[len(mark) :].strip()
    if m := re.match(r"^([\d,]+)\s*[×x]\s*(.+)$", body):
        return f"{mark}{_compact_pool_qty(m[1])} × {m[2]}"
    return tok


def _disp_items(joined: str) -> str:
    sep = ui("common.list_separator") if i18n.is_en() else "、"
    return sep.join(_pool_token_disp(t) for t in joined.split("、") if t)


def _render_pool_rewards(items):
    rows = _pool_items(items)
    sep = ui("common.list_separator") if i18n.is_en() else "、"
    return sep.join(_pool_token_disp(row) for row in rows)


def _pool_key_en(key: str) -> str:
    """奖励池档位键 → 英文显示（等级50-55 → Lv 50-55；阶段N → Tier N）。"""
    if key.startswith("等级"):
        return "Lv " + key.replace("等级", "")
    m = re.match(r"^阶段(\d+)$", key)
    if m:
        return f"Tier {m.group(1)}"
    return _BOUNTY_LABEL_EN.get(key, key)


_MOD_NAMES: Optional[set] = None

_RECIPE_NAMES: Optional[set] = None


def _de_names(filename: str) -> set:
    """读取 build_de_data.py 生成的官方名集合（MOD / 可制造物）。"""
    try:
        return set(json.loads((paths.PKG_DATA / "de" / filename).read_text(encoding="utf-8")))
    except Exception:  # noqa: BLE001
        return set()


def _pool_items(items: list) -> list[str]:
    """赏金奖励：合并同名（数量取最高，不累加），部件蓝图 / MOD 分别着色。

    着色标记交给 render.py 的 _draw_tokens 解析：
      ▣ 战甲武器部件、蓝图 -> 橙金
      ★ MOD                -> 亮金

    判定优先用 DE 官方名集合（``mod_names_zh.json`` / ``recipe_names_zh.json``，
    由 ExportUpgrades / ExportRecipes + 官方简中词表生成），关键词表只作兜底 ——
    旧实现纯靠关键词，「混沌蛇主之苦」「欺谋狼主之恨」这类 MOD 就不带标记。
    """
    global _MOD_NAMES, _RECIPE_NAMES
    if _MOD_NAMES is None:
        _MOD_NAMES = _de_names("mod_names_zh.json")
    if _RECIPE_NAMES is None:
        _RECIPE_NAMES = _de_names("recipe_names_zh.json")
    _num_re = re.compile(r"^([\d,]+)\s*[×x]\s*(.+)$")
    merged: dict[str, str] = {}
    order: list[str] = []
    for raw in items:
        raw = raw.strip().lstrip("★▣")  # 去掉可能已带的着色标记，保证幂等
        m = _num_re.match(raw)
        if m:
            qty, name = m.group(1), m.group(2).strip()
        else:
            qty, name = "", raw
        key = name.replace(" ", "").lower()
        if key in merged:
            old_q = (
                merged[key].split("×")[0].strip().replace(",", "") if "×" in merged[key] else "0"
            )
            try:
                if int(qty.replace(",", "") or 0) > int(old_q or 0):
                    merged[key] = raw
            except ValueError:
                pass
        else:
            merged[key] = raw
            order.append(key)
    out = []
    mod_kw = (
        "预言",
        "角斗士",
        "私法",
        "技法",
        "合成",
        "机甲",
        "预见",
        "通灵",
        "电涌",
        "狂暴化",
        "致残突击",
        "得到救赎",
        "生长之力",
        "反抗军",
        "快枪手",
        "失效",
        "震惊",
        "蛇主",
        "狼主",
        "枭主",
    )
    # 注意不含单字“刃”：否则“尖刃弹头”这类 MOD 会被误判成武器部件。
    part_kw = (
        "蓝图",
        "枪管",
        "枪机",
        "枪托",
        "机体",
        "头部",
        "系统",
        "握柄",
        "刀刃",
        "弓弦",
        "星体",
        "护手",
        "刀身",
        "剑柄",
    )
    for key in order:
        raw = merged[key]
        base = re.sub(r"\s*蓝图$", "", raw).strip()
        is_mod = raw in _MOD_NAMES or any(k in raw for k in mod_kw)
        is_part = base in _RECIPE_NAMES or raw in _RECIPE_NAMES or any(k in raw for k in part_kw)
        if is_mod and not is_part:
            out.append(f"★{raw}")
        elif is_part:
            out.append(f"▣{raw}")
        else:
            out.append(raw)
    return out


def _fmt_pool_items(items: list) -> str:
    return "、".join(_pool_items(items))


try:
    _BOUNTY_POOLS = json.loads((paths.PKG_DATA / "bounty_pools.json").read_text(encoding="utf-8"))
except Exception:  # noqa: BLE001
    _BOUNTY_POOLS = {}

# DE 奖励池表名里的 Tier -> bounty_pools 的通用档位键（TierA..E 即 1..5 阶）
_TIER_POOL_KEY = {
    "TierA": "阶段1",
    "TierB": "阶段2",
    "TierC": "阶段3",
    "TierD": "阶段4",
    "TierE": "阶段5",
}

# 但部分 syndicate 的 Tier 字母并不按等级升序，必须按 syndicate 覆盖：
# 火卫二实测 TierA=5-15、TierC=15-25、TierB=25-30、TierD=30-40、TierE=40-60，
# 若沿用字母顺序会把「阶段2(蛮暴之力)」与「阶段3(露天开采)」整体互换。
_TIER_POOL_KEY_BY_SYNDICATE = {
    "Entrati": {
        "TierA": "阶段1",
        "TierC": "阶段2",
        "TierB": "阶段3",
        "TierD": "阶段4",
        "TierE": "阶段5",
    },
}

# 非 TierA-E 的特殊池：按 syndicate + rewards 表名特征定位
_SPECIAL_POOL_KEY = {
    # 合一众（Narmer）赏金：地球与金星共用同一张 NarmerTableXRewards，
    # 池内容也一致，故两边都指向唯一的「合一众」键。
    # （旧实现把地球的指到 `尸鬼净化`、金星的指到 `合一众·阶段6`，两处内容都是错的）
    "Ostrons": {"Narmer": "合一众"},
    "Solaris United": {
        "Narmer": "合一众",
        # 深矿钢铁档 → 钢铁版奖励池（`NokkoColonyRewardsSteel*` 三张表合并，
        # 普通版另有「深矿·企业重组」池）
        "NokkoColonyRewardsSteel": "深矿·企业重组·钢铁",
    },
    # 隔离库三档在 DE 侧各有独立奖励表：VaultBountyTierA/B/C
    # 分别对应 30-40 / 40-50 / 50-60 级，旧实现把三者并成一个「隔离库」池，
    # 导致三档奖励完全一样。
    "Entrati": {
        "VaultBountyTierA": "隔离库1阶",
        "VaultBountyTierB": "隔离库2阶",
        "VaultBountyTierC": "隔离库3阶",
    },
}

_SPECIAL_TAG = {
    "Narmer": "合一众",
    # 深矿（NokkoColony）钢铁之路档：**社区观测**登记（见 de_worldstate
    # SOLARIS_SUPPLEMENT_JOBS）—— 卡面标签同时标「钢铁之路」与「社区观测」，
    # 让读者知道这一档既不来自 DE 接口、也属于钢铁之路难度；
    # 奖励走**钢铁版**池（`NokkoColonyRewardsSteel*`，列 A/B/C 全部轮次）。
    "NokkoColonyRewardsSteel": "钢铁之路 · 社区观测",
    "VaultBountyTierA": "隔离库1阶",
    "VaultBountyTierB": "隔离库2阶",
    "VaultBountyTierC": "隔离库3阶",
}

_CONTINENT_TARGET = {
    # —— 英文写法（按小写子串匹配）——
    "earth": "Ostrons",
    "cetus": "Ostrons",
    "plains": "Ostrons",
    "venus": "Solaris United",
    "vallis": "Solaris United",
    "fortuna": "Solaris United",
    "nokko": "Solaris United",
    "deep mine": "Solaris United",
    "heist": "Solaris United",
    "deimos": "Entrati",
    "cambion": "Entrati",
    "necralisk": "Entrati",
    "vault": "Entrati",
    "zariman": "Holdfasts",
    "chrysalith": "Holdfasts",
    "sanctum": "EntratiLab",
    "anatomica": "EntratiLab",
    "hex": "HexCity",
    "hollvania": "HexCity",
    "höllvania": "HexCity",
    "fornax alliance": "TauFornax",
    "fornax": "TauFornax",
    "tau": "TauFornax",
    "manifold": "TauFornax",
    "rustgarden": "TauFornax",
    "lastbloom": "TauFornax",
    "地球": "Ostrons",
    "夜灵": "Ostrons",
    "希图斯": "Ostrons",
    "尸鬼": "Ostrons",
    "金星": "Solaris United",
    "山谷": "Solaris United",
    "奥布": "Solaris United",
    "索拉里": "Solaris United",
    "福尔图娜": "Solaris United",
    "深矿": "Solaris United",
    "抢劫": "Solaris United",
    "火卫二": "Entrati",
    "魔胎": "Entrati",
    "英择谛": "Entrati",
    "隔离库": "Entrati",
    "六人组": "HexCity",
    "1999": "HexCity",
    "霍瓦尼亚": "HexCity",
    "实验室": "EntratiLab",
    "解剖": "EntratiLab",
    "圣所": "EntratiLab",
    "扎里曼": "Holdfasts",
    "羽化": "Holdfasts",
    "虚空天使": "Holdfasts",
    "熔城联盟": "TauFornax",
    "熔城": "TauFornax",
    "万生巢": "TauFornax",
    "长者锈园": "TauFornax",
    "终绽休息室": "TauFornax",
    "焚市聯盟": "TauFornax",
    "焚市联盟": "TauFornax",
    "焚市": "TauFornax",
    "生成場": "TauFornax",
    "長老鏽苑": "TauFornax",
    "末花貴賓室": "TauFornax",
}


def _resolve_bounty_pool(syndicate: str, job: dict) -> tuple[dict, str, str]:
    """按 DE 下发的 rewards 表名定位奖励池，返回 (池内容, 语义标签, 当前轮次)。

    为何不按“第几个 job -> 阶段N”推断：Entrati 的 job 顺序与 Tier 并不对应
    （job2 是 TierC、job3 是 TierB），按位置索引会整体错位；且 100-100 档的
    Tier 与 40-60 档相同，旧实现把它硬套到钢铁之路池，于是两档奖励完全重复。
    以 DE 的 rewards 表名（VenusTierETableARewards / NarmerTableARewards …）
    为准才可靠。

    表名末段的 TableA/B/C 即该赏金**当前生效的轮次**（如
    VaultBountyTierATableBRewards -> B 轮），直接取自 DE，无需自己推算。
    """
    pools = _BOUNTY_POOLS.get(syndicate or "", {})
    table = job.get("rewardTable") or ""
    tag, key = "", ""
    for mark, t in _SPECIAL_TAG.items():
        if mark in table:
            k = _SPECIAL_POOL_KEY.get(syndicate, {}).get(mark, "")
            if k:  # 该 syndicate 未配置此特殊池时不打标签，回落 Tier 匹配
                tag, key = t, k
            break
    if not key:
        m = re.search(r"Tier([A-E])", table)
        if m:
            tbl = _TIER_POOL_KEY_BY_SYNDICATE.get(syndicate, _TIER_POOL_KEY)
            key = tbl.get("Tier" + m.group(1), "")
    lv = job.get("enemyLevels") or []
    if not tag and len(lv) >= 2 and lv[0] == lv[1] == 100:
        tag = "钢铁之路"  # 100-100 的常规赏金即钢铁之路变体
    rm = re.search(r"Table([ABC])Rewards", table)
    return (pools.get(key) or {}), tag, (rm.group(1) if rm else "")


# ---------------------------------------------------------------------------
# 赏金：高价值奖励过滤 + 地区轮换汇总
# ---------------------------------------------------------------------------

# 用户关心的只有这几类：MOD（★）/ 部件·蓝图（▣）/ 债券 / 遗物 / 各地区特色资源。
# 现金匣、内融核心、聚魂晶体、赤毒、各种鱼和矿石每档都一样，列出来只会淹掉重点。
_HV_KEEP_KW = (
    "债券",
    "遗物",
    "绒翎",
    "音魂",
    "浆质",
    "阿耶檀识琥珀星",
    "赋能槽连接器",
    "熔城联盟",
    "塑像",
)

# ▣ 是渲染层按关键词猜的，个别资源会被误标成「部件」——这里再摘掉。
_HV_DROP_KW = ("神经元", "奥罗金电池")


def _is_high_value(token: str) -> bool:
    """★MOD / ▣部件·蓝图 无条件保留，另保留债券、遗物与地区特色资源。"""
    t = token.strip()
    if any(k in t for k in _HV_DROP_KW):
        return False
    return t.startswith(("★", "▣")) or any(k in t for k in _HV_KEEP_KW)


def _fmt_high_value(items: Iterable[str]) -> str:
    """只保留高价值奖励：MOD（★）/ 部件·蓝图（▣）/ 债券 / 遗物 / 特色资源。

    先交给 :func:`_fmt_pool_items` 合并同名并打上 ★/▣ 标记，再按标记与关键词
    筛选 —— 顺序不能反，否则「Nokko机体蓝图」这种表里没带标记的部件
    无法与货币区分开。
    """
    merged = _fmt_pool_items(list(items))
    return "、".join(t for t in merged.split("、") if t and _is_high_value(t))


def _ordered_tier_keys(pool: dict) -> list[str]:
    """档位键排序：具名档（阶段N / 隔离库N阶）保持文件顺序，等级档按等级升序。"""

    def _lv_num(key: str) -> int:
        m = re.search(r"\d+", key)
        return int(m.group()) if m else 0

    named = [k for k in pool if not k.startswith("等级")]
    lv = [k for k in pool if k.startswith("等级")]
    lv.sort(key=_lv_num)
    return named + lv


def _region_tier_keys(pool: dict) -> list[str]:
    """地区级轮换只统计真正的赏金档位。

    抢劫 / 深矿 / 尸鬼净化是**另一套活动**的奖励池（抢劫有 27 条、深矿 3 板），
    混进来会把「陀螺磁抵系统、维加环形装置…」也算成本地区赏金该给的东西。
    """
    keep = [
        k
        for k in pool
        if k.startswith("阶段")
        or k.startswith("等级")
        or k == "合一众"
        or k.startswith("隔离库")
        or k.startswith(("万生巢 ", "长者锈园 ", "终绽休息室 "))
    ]
    return _ordered_tier_keys({k: pool[k] for k in keep})


def _pool_at_rot(pool: dict, rot: str) -> list:
    """取某档在当前轮次下的奖励；该轮次缺内容时回落为 A/B/C 合并。"""
    if rot and pool.get(rot):
        return list(pool[rot])
    out: list = []
    for r in ("A", "B", "C"):
        out.extend(pool.get(r) or [])
    return out


def release_bounty_pool() -> None:
    global _POOL_EN_REV, _MOD_NAMES, _RECIPE_NAMES
    with _POOL_EN_LOCK:
        _POOL_EN_REV = _MOD_NAMES = _RECIPE_NAMES = None
