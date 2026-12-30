"""本地别名、商店路径和中英物品索引，不依赖网络。"""

from __future__ import annotations

import difflib
import json
import re
from copy import deepcopy
from typing import Iterable, Optional

from .. import paths
from ..logging_compat import logger

from .endpoints import DATA_DIR, STOREITEMS_ZH_NAME

# ---- StoreItems 反查表（2026-10-04）：警报奖励换名的第一级 ----
# 构建期产物（scripts/build_storeitems_zh.py）；带 mtime 守卫，热重载后自动重读。
_STOREITEMS_ZH: Optional[dict] = None
_STOREITEMS_ZH_STAMP: Optional[float] = None


def store_items_path_variants(path: str) -> list[str]:
    """StoreItems 路径的等价形态（查表用，顺序：原样 → 去 StoreItems 段）。

    警报奖励路径多一段 ``/Lotus/StoreItems``，而 DE 导出键是 ``/Lotus/Types/...``
    （2026-10-04 实测：导出里 0 个键以 /Lotus/StoreItems 开头；
    另有 ``/Lotus/Types/StoreItems/...`` 变体）。
    """
    out = [path]
    if path.startswith("/Lotus/StoreItems/"):
        out.append("/Lotus/" + path[len("/Lotus/StoreItems/") :])
    if path.startswith("/Lotus/Types/StoreItems/"):
        out.append("/Lotus/Types/" + path[len("/Lotus/Types/StoreItems/") :])
    return out


def store_item_zh(path: str) -> str:
    """StoreItems 路径 → 官方简中名（查不到返回 ''，绝不造名）。"""
    global _STOREITEMS_ZH, _STOREITEMS_ZH_STAMP
    try:
        p = paths.read_path(STOREITEMS_ZH_NAME)
        stamp = p.stat().st_mtime
    except OSError:
        return ""
    if _STOREITEMS_ZH is None or _STOREITEMS_ZH_STAMP != stamp:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:  # noqa: BLE001
            logger.warning("storeitems_zh.json 读取失败：%s", e)
            return ""
        if not isinstance(data, dict):
            logger.warning("storeitems_zh.json 结构异常：顶层非 JSON 对象")
            return ""
        items = data.get("items")
        _STOREITEMS_ZH = items if isinstance(items, dict) else {}
        _STOREITEMS_ZH_STAMP = stamp
    for k in store_items_path_variants(path):
        v = _STOREITEMS_ZH.get(k)
        if v:
            return v
    return ""


# ---------------------------------------------------------------------------
# 错别字容忍：中文名/英文名的模糊命中
# ---------------------------------------------------------------------------
def fuzzy_hits(
    query: str, candidates: Iterable[str], n: int = 3, cutoff: Optional[float] = None
) -> list[str]:
    """在候选名里找与 query 形近的项（支持中文错别字，如 波斯顿→伯斯顿）。

    分档阈值：>=4 字 0.70 / 3 字 0.60 / **2 字 0.75**（且要求至少一个字相同，
    否则「绝路」会把「绝望」也算进来）。
    ★ 2026-10-05：2 字档由 0.50 提到 0.75 —— 两个字里只共享一个字的 difflib
      ratio **恰好 = 0.5**，0.50 等于「共用一个字即命中」（`wm 圣剑` 被硬配到
      「剑风」reach、`wm 呼风` 配到「旋风」）。0.75 起：2 字对 2 字需全同（1.0）、
      2 字对 3 字需共享两字（0.8）；表里真实存在的 2 字名走 zh_contains 精确命中，
      不依赖本档（实测 125/125 不受影响）。
    """
    q = (query or "").strip()
    if len(q) < 2:
        return []
    pool = [c for c in candidates if c and abs(len(c) - len(q)) <= 2]
    if not pool:
        return []
    if cutoff is None:
        cutoff = 0.70 if len(q) >= 4 else (0.60 if len(q) == 3 else 0.75)
    hits = difflib.get_close_matches(q, pool, n=max(n * 3, n), cutoff=cutoff)
    if len(q) == 2:
        hits = [h for h in hits if set(h) & set(q)]
    return hits[:n]


# ---------------------------------------------------------------------------
# 紫卡武器变体名的中文补全（2026-09-24）
#
# dispositions_rivenmirror.json 的补全条目里有 48 条没有中文名（Prime 系新
# 武器 / MK1 系 / 组合枪 (Primary)(Secondary) / 守护武器 / Kuva 系…），
# 倾向卡会直接漏出英文（用户实测：翠雀家族里「Larkspur Prime 倾向 0.80 步枪」）。
# 补全来源逐级降级，**补不到就保持英文，不猜**。
# ---------------------------------------------------------------------------

# 组合枪腔体名（KB 组合枪部件表口径：08 其他与机制术语）。
# ⚠ Gaze 在 KB 另有一处「凝视」，组合枪部件节用的是「凝目」，按部件节取。
_KITGUN_CHAMBER_ZH = {
    "catchmoon": "捕月",
    "gaze": "凝目",
    "rattleguts": "响胆",
    "sporelacer": "孢射",
    "tombfinger": "墓指",
    "vermisplicer": "虫置",
}

# 派系/品质前缀（WM/DE 官方写法：棱晶·什长双枪 / 赤毒·低音爆囊 / 终幕·血肢）
_VARIANT_PREFIX_ZH = (
    ("prisma", "棱晶·"),
    ("kuva", "赤毒·"),
    ("tenet", "信条·"),
    ("coda", "终幕·"),
    ("sancti", "圣洁·"),
    ("rakta", "绯红·"),
    ("telos", "终极·"),
    ("synoid", "共生·"),
    ("vaykor", "惩击·"),
    ("secura", "保障·"),
    ("vandal", None),
)

# 品质后缀（官方写法：马谢特砍刀·亡魂 / 凯旋将军·破坏者）
_VARIANT_SUFFIX_ZH = (("prime", " Prime"), ("vandal", "·破坏者"), ("wraith", "·亡魂"))


def _norm_name_key(s: str) -> str:
    """变体名查表用归一化：小写 + 把 -/_/空白统一成单空格。"""
    return re.sub(r"[\s\-_]+", " ", (s or "").strip().lower())


def localize_variant_en(en: str, base_zh: dict) -> str:
    """英文变体名 → 中文写法（母武器官方简中 + 变体词拼装）。

    Args:
        en: 英文名，如 ``Larkspur Prime`` / ``MK1-Braton`` /
            ``Tombfinger (Secondary)`` / ``Kuva Grattler``。
        base_zh: ``{归一化英文基名: 官方简中}``（母武器译名查询表）。

    Returns:
        中文写法；规则不认识或基名查不到时返回空串（调用方保持英文）。
    """
    name = (en or "").strip()
    if not name:
        return ""

    def _base(key: str) -> str:
        return base_zh.get(_norm_name_key(key), "")

    # 组合枪腔体：Tombfinger (Secondary) → 墓指（次要）
    m = re.match(r"^(.+?)\s*\((Primary|Secondary)\)$", name, re.I)
    if m:
        b = _KITGUN_CHAMBER_ZH.get(_norm_name_key(m.group(1))) or _base(m.group(1))
        if b:
            return b + ("（主要）" if m.group(2).lower() == "primary" else "（次要）")
        return ""
    # MK1- 系：MK1-Braton → MK1-布莱顿
    m = re.match(r"^MK1-(.+)$", name, re.I)
    if m:
        b = _base(m.group(1))
        return f"MK1-{b}" if b else ""
    low = name.lower()
    # 前缀系：Prisma / Kuva / Tenet / Coda / 派系武器
    for pre, zhprefix in _VARIANT_PREFIX_ZH:
        if zhprefix and low.startswith(pre + " "):
            b = _base(name[len(pre) + 1 :])
            return f"{zhprefix}{b}" if b else ""
    # 后缀系：Prime / Vandal / Wraith
    for suf, zhsuffix in _VARIANT_SUFFIX_ZH:
        if low.endswith(" " + suf):
            b = _base(name[: -(len(suf) + 1)])
            return f"{b}{zhsuffix}" if b else ""
    return ""


def _name_en_zh() -> dict:
    """本地 DE 官方英简对照，与 Wiki 和检索入口共享。"""
    return paths.table_section(paths.load_table("de/name_en_zh.json"), "names")


# ---------------------------------------------------------------------------
# ★ 2026-10-03（紫卡变体倾向走本地表）：中英名映射**不再经 WM 物品表**。
#   玄骸武器（赤毒/信条/终幕）本体不可交易 —— WM 全量 3892 条里 **0 条武器**
#   ⇒ 绕 WM 的映射必然拿不到它们的英文名/中文名，家族候选与手输变体名双路全挂
#   （「鳄神」卡反推 0.8 = 赤毒·鳄神 无匹配；手输「赤毒·鳄神」取不到 0.8）。
#   改用本地三表**级联**（任一命中即用）：
#     · core/data/weapons_stats.json   {uniqueName: {name(en), zh}}
#     · core/data/de/name_en_zh.json   键为小写英文名
#     · core/data/de/de_items_zh.json
#   ★ 三表全无的 232 件里有倾向的仅 34 件（Kuva Ghoulsaw / Coda Bubonico /
#     Afentis Prime / Zaw 部件 …）⇒ 退回英文名显示，**绝不丢候选**（用户红线）。
# ---------------------------------------------------------------------------

# ★ 2026-10-03：原先这里有一张手工补录表（_LOCAL_NAME_PATCH: Coda Bubonico）。
#   构建脚本补收 DE 官方家族表（riven_families.json 819 件）进 name_space 后，
#   `终幕·横痃重炮` 已由 ② de/name_en_zh.json 桥接直接命中 ⇒ 补丁删除，
#   中英对照保持**单一真源**（构建期生成，运行期只读表）。


def _norm_name(s: str) -> str:
    """名字归一（去空白/中点/连字符 + 小写）——三表与查询侧同口径。"""
    return re.sub(r"[\s·\-_]+", "", (s or "").lower())


@paths.table_index("weapons_stats.json", "de/name_en_zh.json")
def _local_name_index(weapons: dict, translations: dict) -> tuple:
    """三表按优先级取首条双语记录，源表换代后重建。"""
    en_zh: dict = {}
    zh_en: dict = {}

    def _put(en, zh):
        e, z = _norm_name(en), _norm_name(zh)
        if e and z and e != z:
            en_zh.setdefault(e, zh)
            zh_en.setdefault(z, en)

    for weapon in weapons.values():
        if isinstance(weapon, dict):
            _put(weapon.get("name"), weapon.get("zh"))
    for en, zh in paths.table_section(translations, "names").items():
        if isinstance(zh, str):
            _put(en, zh)
    try:
        raw = json.loads((DATA_DIR / "de" / "de_items_zh.json").read_text(encoding="utf-8"))
        for it in raw.get("items") or []:
            _put(it.get("en"), it.get("zh"))
    except (OSError, ValueError, AttributeError):
        pass
    return en_zh, zh_en


# ★ 2026-10-03 双模式条目（组合枪 Primary/Secondary、空枪 Atmosphere、
#   Vinquibus (Melee)、Dark Split-Sword 双形态）的中文模式后缀 —— 与
#   WM 拆分行的官方写法一致（捕月（主要））。
_MODE_ZH = {
    "primary": "（主要）",
    "secondary": "（次要）",
    "atmosphere": "（大气）",
    "melee": "（近战）",
    "dual swords": "（双剑）",
    "heavy blade": "（重刃）",
}


def _zh_name_of_en(en: str) -> str:
    """英文名 → 中文名（本地三表级联；查不到返回 ""）。

    ★ 2026-10-03：带模式后缀的名字（如 Catchmoon (Primary)）三表没有
    整名时，按「基名中文 + 模式后缀」拼装（家族候选显示用）。
    """
    en_zh, _ = _local_name_index()
    hit = en_zh.get(_norm_name(en))
    if hit:
        return hit
    m = re.match(r"^(.+?)\s*\(([^)]+)\)\s*$", (en or "").strip())
    if m:
        mode = _MODE_ZH.get(m.group(2).strip().lower())
        base = en_zh.get(_norm_name(m.group(1)))
        if mode and base:
            return base + mode
    return ""


def _en_name_of_zh(zh: str) -> str:
    """中文名 → 英文名（本地三表级联；「一套/组合包/蓝图」尾缀先剥）。

    查不到返回 "" —— 调用方按「原串可能是英文名」继续试，不要失败退出。
    """
    _, zh_en = _local_name_index()
    z = _norm_name(zh)
    for suf in ("一套", "组合包", "蓝图", "set", "blueprint", "blueprints"):
        if z.endswith(suf) and len(z) > len(suf):
            z = z[: -len(suf)]
            break
    return zh_en.get(z, "")


def load_aliases() -> dict:
    # 客户端可改自己的别名映射，原始字符串与检索读者共享。
    return deepcopy(paths.load_json(DATA_DIR / "aliases.json"))


def release_catalog():
    global _STOREITEMS_ZH, _STOREITEMS_ZH_STAMP
    _STOREITEMS_ZH = _STOREITEMS_ZH_STAMP = None
