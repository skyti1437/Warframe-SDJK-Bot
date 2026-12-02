# -*- coding: utf-8 -*-
"""Wiki 的同代双语正文、随包结构化资料和卡片格式化。"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache, wraps
from pathlib import Path

from typing import Optional

try:
    from . import damage_calc as dc, drops, i18n, matching
    from . import paths as _paths
    from .ui_messages import ui
except ImportError:  # 离线脚本把 core/ 当顶层路径导入时
    if __package__:
        raise
    import damage_calc as dc
    import drops
    import i18n
    import matching
    import paths as _paths
    from ui_messages import ui

L = i18n.L

_EFFECT_ZH_FILE = Path(__file__).resolve().parent / "data" / "wiki_effect_zh.json"

# 效果行：「效果（满级 5）：+40% Status Chance per Combo Multiplier」
_EFFECT_LINE = re.compile(r"^(?P<head>效果(?:（[^）]*）)?)：(?P<val>.+)$")


def cached_index(build):
    """同一只读索引的并发首查只加载一次，清理也等待在途构建。"""
    cached = lru_cache(maxsize=1)(build)
    lock = threading.Lock()

    @wraps(build)
    def get():
        with lock:
            return cached()

    def clear():
        with lock:
            cached.cache_clear()

    get.cache_clear = clear
    get.cache_info = cached.cache_info
    return get


@cached_index
def _effect_zh() -> dict:
    """英文效果文本（归一化）→ 中文译文。

    自建翻译表：DE 导出里**没有**这些整句效果的中文（实测 dict.zh 0 命中，
    它们来自 WFCD 的英文文本），术语表式转换也做不了整句 —— 见文件 _meta。
    """
    try:
        d = json.loads(_EFFECT_ZH_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    table = d.get("effects") if isinstance(d, dict) else None
    return table if isinstance(table, dict) else {}


def _localize_effect(text: str) -> str:
    """效果行的值查翻译表换中文；表里没有就原样保留。

    表里既有**纯英文整句**的译文，也有几行「半中半英」的人工覆盖
    （知识库术语转换残留，见 wiki_effect_zh.json 的 _meta）——所以这里
    不再按「值是否含中文」提前跳过，直接查表。
    """
    m = _EFFECT_LINE.match(text or "")
    if not m:
        return text
    if (
        i18n.is_en()
    ):  # 英文模式：数据里的效果句本来就是 wiki 英文原文，不走中文译表、不做中文排版整理
        return text
    zh = _effect_zh().get(_norm(m.group("val").strip()))
    if not zh:
        # ★ 2026-10-22（维护者 10-19 报）：**表里没有**这条效果 ⇒ 卡面直接显示英文原文，
        #   于是夹着英文 `and`、行末还留英文句点。这里只做**排版卫生**（不翻译、不猜词）。
        #   ⚠ 不能改数据里的效果行 —— 那是翻译表的**键**，改了查表就失效（见生成器注释）。
        return tidy_effect_text(text)
    return f"{m.group('head')}：{zh}"


def tidy_effect_text(text: str) -> str:
    """未命中翻译表的英文效果行：夹的 ` and ` → 「 和 」、去掉行末英文句点。"""
    s = re.sub(r"\s+and\s+", " 和 ", text or "")
    s = re.sub(r"\s*\.\s*$", "", s)
    return s


# DE 导出变量占位符（知识库正文保留了官方模板的 〈DAMAGE〉 这类 token）。
# 数值不在导出包内（pep 只有模板、WFCD 也未替换，wiki 被 CF 拦）——
# 按 2026-09-24 用户口径处理：能读顺的**直接删**，后随单位的换 X。
_UNIT_AFTER = set("%×") | {"秒", "米", "次", "层", "倍", "点", "个", "名", "发", "枚", "颗", "段"}
_PH_RE = re.compile(r"〈[^〉]+〉")
_COLOR_RE = re.compile(r"〈(?:OPEN_COLOR|CLOSE_COLOR)〉", re.I)

# —— 半角富文本标签（2026-09-29 v1.1.1 根治）——
# 官方整句里夹杂 <DT_FIRE_COLOR>（伤害类型着色）、<LOWER_IS_BETTER>（低更优标记）
# 这类**纯格式**标签，以及 <ENERGY>/<SHIELD>/<AFFINITY_SHARE>（词形已在后文）与
# <SECONDARY_FIRE>（无后随词，须映射中文）。旧实现只清全角〈〉，半角会原样上卡
# （de_worldstate._ANY_SLOT_RE 显式排除 <>，兜不到）。数据与渲染双清：
# 数据侧同规则已施于 wiki_effect_zh.json（92 条），此处为防线；tests 有哨兵断言。
_HW_TAG = re.compile(r"<([A-Z_][A-Z0-9_]*)>")
_HW_WORD_AFTER = {"ENERGY": "能量", "SHIELD": "护盾", "AFFINITY_SHARE": "经验共享"}
_HW_MAP_ALWAYS = {"SECONDARY_FIRE": "次要射击"}
_HW_WORD_AFTER_EN = {"ENERGY": "Energy", "SHIELD": "Shield", "AFFINITY_SHARE": "Affinity Share"}


def _clean_hw_tags(text: str) -> str:
    """半角富文本标签清洗：纯格式剥除；有后随中文词的删；无后随词的映射；
    收尾统一空格（双空格、中文间空格、标点前空格）。数字一律不动。"""

    def sub(m: "re.Match[str]") -> str:
        tag = m.group(1)
        if tag in _HW_MAP_ALWAYS:
            return ui("wiki.hw_secondary_fire")
        key = {
            "ENERGY": "wiki.hw_energy",
            "SHIELD": "wiki.hw_shield",
            "AFFINITY_SHARE": "wiki.hw_affinity_share",
        }.get(tag)
        if key:
            word = ui(key)
            rest = (text or "")[m.end() :].lstrip()
            return "" if rest.lower().startswith(word.lower()) else word
        return ""  # <DT_*_COLOR> / <LOWER_IS_BETTER> 等

    t = _HW_TAG.sub(sub, text or "")
    t = re.sub(r" {2,}", " ", t)
    t = _SPACE_BETWEEN_CJK.sub("", t)
    t = _SPACE_BEFORE_PUNCT.sub(r"\1", t)
    return t


# 删掉占位符后残留的空格（中文之间 / 标点前不留空格）
_CJK = "一-鿿，。；、（）"
_SPACE_BETWEEN_CJK = re.compile(rf"(?<=[{_CJK}])\s+(?=[{_CJK}])")
_SPACE_BEFORE_PUNCT = re.compile(r"\s+([，。；、）])")

# 极性名 → 图标键（core/data/icons/polarity/<key>.png，wiki 抓取；渲染层
# 画行内小图标，见 core/render.py::_draw_polarity_icon）。Aura 没有独立图标
# 文件（wiki 极性页实测），保留文字。
_POLARITY_KEY = {
    "madurai": "madurai",
    "vazarin": "vazarin",
    "naramon": "naramon",
    "zenurik": "zenurik",
    "penjaga": "penjaga",
    "unairu": "unairu",
    "umbra": "umbra",
}
_POL_NAME_RE = re.compile(r"\b(Madurai|Vazarin|Naramon|Zenurik|Penjaga|Unairu|Umbra)\b", re.I)


def _mark_polarity(text: str) -> str:
    """极性行里给极性名前加图标标记（只处理含「极性」的行，避免误伤
    「Excalibur Umbra」这类同名词）。"""
    if "极性" not in text:
        return text

    def sub(m: "re.Match[str]") -> str:
        name = m.group(1)
        key = _POLARITY_KEY.get(name.lower())
        return f"⟦pol:{key}⟧{name}" if key else name

    return _POL_NAME_RE.sub(sub, text)


def _localize(text: str) -> str:
    """占位符读顺化 + 极性行附图标标记。

    数值拿不到（导出包只有模板），所以：
    * 后随单位（``%`` ``×`` 秒 米 次 层…）→ 换 ``X``（「伤害增加 X%」「X 秒」）；
    * 其余位置**连同空格删掉**（「能造成 〈DAMAGE〉 伤害的冲击波」→
      「能造成伤害的冲击波」，2026-09-24 用户口径：读顺优先）；
    * 〈OPEN_COLOR〉/〈CLOSE_COLOR〉 是富文本记号，删掉。
    """
    t = _COLOR_RE.sub("", text or "")
    t = _clean_hw_tags(t)  # 半角富文本（<DT_FIRE_COLOR> 等），同上口径

    def sub(m: "re.Match[str]") -> str:
        return "X" if t[m.end() : m.end() + 1] in _UNIT_AFTER else ""

    t = _PH_RE.sub(sub, t)
    t = _SPACE_BETWEEN_CJK.sub("", t)
    t = _SPACE_BEFORE_PUNCT.sub(r"\1", t)
    t = t.replace("：；", "：")  # 源自「On Kill:；…」的残留搭配
    t = re.sub(r" {2,}", " ", t).strip()
    return _mark_polarity(t)


def _norm(s: str) -> str:
    """与 core/search.py::_norm 同口径。"""
    return " ".join(re.sub(r"[^0-9a-z一-鿿]+", " ", (s or "").lower()).split())


class _EntryRows(list):
    """保留原 entries 接口，旁挂每条记录的来源与资产身份。"""

    def __init__(self, rows, assets, pvp=(), views=None):
        super().__init__(rows)
        self.assets = assets
        self.pvp = frozenset(pvp)
        self.views = views or {}


@dataclass(frozen=True)
class WikiView:
    table: tuple
    english: dict
    version: str = ""


_EMPTY_VIEW = WikiView(((), {}, {}), {})
_VIEW: ContextVar[WikiView] = ContextVar("wiki_view", default=_EMPTY_VIEW)
PACK_ID = "wiki-intro"


@contextmanager
def use_view(view):
    token = _VIEW.set(view or _EMPTY_VIEW)
    try:
        yield
    finally:
        _VIEW.reset(token)


def decode_view(chinese: bytes, english: bytes, version: str = "") -> WikiView:
    table = parse_table(json.loads(chinese))
    localized = json.loads(english)

    def translations(value):
        return isinstance(value, dict) and all(isinstance(v, str) for v in value.values())

    if (
        not isinstance(localized, dict)
        or not table[0]
        or not all(
            isinstance(row, list)
            and len(row) == 2
            and isinstance(row[0], str)
            and isinstance(row[1], list)
            and all(isinstance(line, str) for line in row[1])
            for row in table[0]
        )
        or localized.get("schema") != 1
        or not isinstance(localized.get("source_sha256"), dict)
        or localized["source_sha256"].get("wiki_intro.json") != hashlib.sha256(chinese).hexdigest()
        or not isinstance(localized.get("cards"), dict)
        or not all(translations(card) for card in localized["cards"].values())
        or not all(translations(localized.get(k)) for k in ("lines", "titles"))
    ):
        raise ValueError("Wiki 中英文结构或正文摘要不一致")
    return WikiView(table, localized, version)


def _decode_snapshot(snapshot):
    if set(snapshot.members) != {"wiki_intro.json", "wiki_intro_en.json"}:
        raise ValueError("Wiki 包成员不完整")
    return decode_view(
        snapshot.read_bytes("wiki_intro.json"),
        snapshot.read_bytes("wiki_intro_en.json"),
        snapshot.version,
    )


def load_view(manager):
    return manager.snapshot_value(PACK_ID, _decode_snapshot) if manager is not None else None


def _table() -> tuple[list, dict, dict]:
    return _VIEW.get().table


def parse_table(data) -> tuple[list, dict, dict]:
    """兼容旧下标、完整身份格式与紧凑数字引用；保留同名资产。"""
    if not isinstance(data, dict):
        return [], {}, {}
    entries, keys, uses = data.get("entries") or [], data.get("keys") or {}, data.get("uses") or {}
    if not (isinstance(entries, list) and isinstance(keys, dict) and isinstance(uses, dict)):
        return [], {}, {}
    if isinstance(data.get("_meta"), dict) and data["_meta"].get("schema") == 3:
        pvp = data.get("pvp") or []
        views = data.get("views") or {}
        if (
            not isinstance(pvp, list)
            or not isinstance(views, dict)
            or not all(
                type(ref) is int or (isinstance(ref, list) and all(type(i) is int for i in ref))
                for ref in keys.values()
            )
        ):
            return [], {}, {}
        return _EntryRows(entries, [], (i for i in pvp if isinstance(i, int)), views), keys, uses
    ids = data.get("id_entries") or {}
    if not isinstance(ids, dict):
        return [], {}, {}
    resolved = {}
    for key, value in keys.items():
        if isinstance(value, int):
            resolved[key] = value
            continue
        indices = []
        for asset_id in value if isinstance(value, list) else []:
            if isinstance(asset_id, str):
                refs = ids.get(asset_id, [])
                if not isinstance(refs, list):
                    return [], {}, {}
                indices.extend(refs)
            elif isinstance(asset_id, int):
                indices.append(asset_id)
        resolved[key] = list(dict.fromkeys(i for i in indices if isinstance(i, int)))
    assets = data.get("assets") or []
    return _EntryRows(entries, assets if isinstance(assets, list) else []), resolved, uses


def candidates(name: str) -> list[dict]:
    """精确中/英文名的全部同名资产；不以显示标题去重。"""
    entries, keys, _ = _table()
    value = keys.get(_norm(name), [])
    indices = [value] if isinstance(value, int) else value if isinstance(value, list) else []
    rows = []
    assets = getattr(entries, "assets", [])
    for i in indices:
        if not isinstance(i, int) or not 0 <= i < len(entries):
            continue
        e = entries[i]
        if not isinstance(e, list) or len(e) != 2:
            continue
        meta = assets[i] if i < len(assets) and isinstance(assets[i], dict) else {}
        rows.append(
            {
                "title": str(e[0]),
                "lines": e[1],
                "index": i,
                "asset_index": i,
                "variant": "pvp" if i in getattr(entries, "pvp", ()) else "normal",
                **meta,
            }
        )
    rows.sort(
        key=lambda x: (
            x.get("variant") == "pvp",
            x.get("source_file") == "08_其他与机制术语.md",
            x["index"],
        )
    )
    out, seen = [], set()
    for row in rows:
        asset_id = row.get("asset_id", row["asset_index"])
        if asset_id not in seen:
            seen.add(asset_id)
            out.append(row)
    return out


def available() -> bool:
    """当前查询是否持有已解析的完整资料包。"""
    return bool(_table()[1])


# 简介数据里的「标签：值」行 → 行文法的 KV 行（◆ 标签：值）；叙述性正文（无标签）原样保留。
_KV_LINE_RE = re.compile(
    r"^(?:(类型)(?:[：:]\s*|\s*)|(定位|获取|效果（[^）]{1,12}）|效果|建造材料|说明|简介|数据|特性|属性"
    r"|总伤害|可交易|商店|自带极性|用途|技能|被动|状态)(?:[：:]\s*|\s+))(.*)$"
)


def _kvify(line: str) -> str:
    """「类型 主武器 MOD｜…」「效果（满级 3）：…」→「◆ 类型：…」「◆ 效果（满级 3）：…」。"""
    m = _KV_LINE_RE.match(line)
    if not m:
        return line
    value = m.group(3).strip()
    return f"◆ {m.group(1) or m.group(2)}：{value}" if value else ""


# ---- 显示层兜底（2026-10-17 用户截图「宝拉」）：上游对 Zaw 部件给的伤害数组是巨型负数（±2.8e22）、
#   暴击 / 触发 / 射速全 0，知识库生成器原样写进了卡片数据。源头闸门由知识库重构 P1 做；这里保证
#   插件即使拿到旧数据也不把乱码画到卡上（不按物品名特判，只按数值规则）。
_DMG_ABS_MAX = 1e6  # 单个伤害分量的合理上限（游戏内最大面板远小于此）
_DMG_PART_RE = re.compile(r"^\s*(\S+?)\s+(-?\d+(?:\.\d+)?)\s*$")
_FLOAT_TAIL_RE = re.compile(r"(\d+\.\d{6,})")
_ZERO_PANEL_RE = re.compile(r"^数据[：:]\s*暴击几率 0%｜暴击倍率 0×｜触发几率 0%｜射速 0\s*$")
MODULAR_NOTE = (
    "说明：Zaw 由打击 + 握柄 + 环扣组合而成，单个部件没有独立面板；实际数值看组合后的武器"
)
_MODULAR_NOTE_EN = (
    "说明：A Zaw is assembled from a Strike + Grip + Link; a single part has no panel of its own,"
    " see the assembled weapon for real stats"
)


def _round_float_tail(m: re.Match) -> str:
    """float32 残渣（0.6000000238418579）→ 最多 3 位小数（0.6）。"""
    try:
        return f"{float(m.group(1)):.3f}".rstrip("0").rstrip(".")
    except ValueError:
        return m.group(1)


def _clean_damage(line: str) -> Optional[str]:
    """「总伤害：T（a 1｜b 2…）」：总伤害 ≤ 0 ⇒ 整行不要；否则丢掉非有限 / 负数 / 超大的分量。"""
    m = re.match(r"^(总伤害[：:]\s*)(-?\d+(?:\.\d+)?)(?:（(.*?)）?)?(…)?$", line)
    if not m:
        return line
    head, total, body = m.group(1), m.group(2), m.group(3) or ""
    keep = []
    for part in [x for x in body.replace("…", "").split("｜") if x.strip()]:
        pm = _DMG_PART_RE.match(part)
        if not pm:
            continue
        try:
            v = float(pm.group(2))
        except ValueError:
            continue
        if v < 0 or v != v or abs(v) > _DMG_ABS_MAX:
            continue
        keep.append(part.strip())
    try:
        t = float(total)
    except ValueError:
        t = 0.0
    if t <= 0:  # 总伤害 ≤ 0 时分量必是垃圾（实测 Zaw 部件「总伤害 0（磁力 0.5｜腐蚀 -2.8e22…）」）
        return None
    if not body:
        return line
    return f"{head}{total}" + (f"（{'｜'.join(keep)}）" if keep else "")


def _sanitize(lines: list[str]) -> list[str]:
    out: list[str] = []
    dropped = False
    modular = next(
        (
            kind
            for kind, labels in (
                ("zaw", ("Zaw 部件",)),
                ("kitgun", ("Kitgun 部件", "组合枪部件", "组合枪 部件")),
                ("amp", ("Amp 部件", "增幅器部件", "增幅器 部件")),
            )
            if any(label in line for label in labels for line in lines)
        ),
        "",
    )
    for raw in lines:
        x = _FLOAT_TAIL_RE.sub(_round_float_tail, raw)
        if x.startswith("总伤害"):
            y = _clean_damage(x)
            if y is None:
                dropped = True
                continue
            x = y
        elif _ZERO_PANEL_RE.match(x):
            dropped = True
            continue
        out.append(x)
    if modular and dropped and not any(x.startswith("说明") for x in out):
        at = next((i + 1 for i, x in enumerate(out) if x.startswith("定位")), 0)
        if modular == "zaw" or i18n.current_lang() != "zh":
            key = "wiki.modular_note" if modular == "zaw" else f"wiki.modular_note.{modular}"
            out.insert(at, ui(key))
    return out


_MAX_RANK_RE = re.compile(r"满级\s*(\d{1,2})(?!\d)")


def _prefer_full_rank(rows: list) -> dict:
    """同名多候选时挑「满级」最高的那条。

    「膛线（Serration）」有满级 3 / 5 / 10 三条同名条目（旧版 / 不同来源的数据），原先取第一条
    ⇒ 卡面写满级 3、+40%，与正常版满级 10、+165% 冲突。只在**标题相同、版本相同**（都不是 PvP，
    或都是 PvP）时按满级挑；首条之外有标题不同的候选就保持原顺序，不跨物品换条目。
    """
    first = rows[0]
    peers = [
        r
        for r in rows
        if r.get("title") == first.get("title") and r.get("variant") == first.get("variant")
    ]
    if len(peers) < 2:
        return first

    def rank(r: dict) -> int:
        for x in r.get("lines") or []:
            m = _MAX_RANK_RE.search(str(x))
            if m:
                return int(m.group(1))
        return -1

    return max(peers, key=rank)


_ACQ_TAIL_RE = re.compile(r"（共\s*(\d+)\s*处）\s*$")
_ACQ_PCT_RE = re.compile(r"\s*(\d+(?:\.\d+)?%)\s*$")


def _split_top(text: str) -> list[str]:
    """按括号外的「；」拆分（括号里的分号属于同一处来源）。"""
    parts, depth, cur = [], 0, ""
    for ch in text:
        if ch in "（(":
            depth += 1
        elif ch in "）)":
            depth = max(0, depth - 1)
        if ch in "；;" and depth == 0:
            parts.append(cur)
            cur = ""
            continue
        cur += ch
    parts.append(cur)
    return [x.strip() for x in parts if x.strip()]


def _acquire_rows(line: str) -> list[str]:
    """「◆ 获取：A 14%；B 13%…（共 30 处）」→ 小节 + 来源表，一处来源一行。

    简介数据把多处掉落串成一行并截断，卡上挤成一团、看不出共几处。规则：
    · 只在括号外的分号处拆；行尾被截断（以「…」结束）时，没有几率的半截末项丢掉；
    · 「虚空遗物（枪管：…；蓝图：…）」拆成「部件｜所在遗物」；
    · 只有一处来源（如「商店 225 铂金」）保持原 KV 行。
    """
    if not line.startswith("◆ 获取："):
        return [line]
    body = line[len("◆ 获取：") :].strip()
    m = _ACQ_TAIL_RE.search(body)
    total = int(m[1]) if m and len(m[1]) <= 9 else 0
    if m:
        body = body[: m.start()]
    cut = body.rstrip().endswith("…")
    body = body.rstrip().rstrip("…").rstrip()

    rm = re.match(r"^(虚空遗物)（(.*?)）?$", body)
    if rm and "；" in rm.group(2):
        inner = _split_top(rm.group(2))
        if cut and len(inner) > 1:
            inner = inner[:-1]  # 截断的最后一个部件只剩半截
        # 小节标题不能带「：」，否则会被当成「标签：值」行、下面的表头接不上
        rows = [
            ui(
                "wiki.acquire_relic_head",
                title="Void Relic" if i18n.is_en() else rm.group(1),
                tail=ui("wiki.acquire_partial") if cut else "",
            ),
            ui("wiki.acquire_relic_columns"),
        ]
        for x in inner:
            part, sep, relics = x.partition("：")
            rows.append(f"· {part}　{relics}" if sep else f"· {x}")
        return rows

    parts = _split_top(body)
    pcts = [_ACQ_PCT_RE.search(x) for x in parts]
    if cut and len(parts) > 1 and pcts[-1] is None and any(pcts):
        parts, pcts = parts[:-1], pcts[:-1]  # 半截末项（地点被截断、没有几率）
    if len(parts) < 2 and not total:
        if cut and parts:  # 截断后只剩一处完整来源：去掉半截，注明还有其他来源
            return [f"◆ 获取：{parts[0]}" + ui("wiki.acquire_other_sources")]
        return [line]
    shown = len(parts)
    if total > shown:
        head = ui("wiki.acquire_total_shown", total=total, shown=shown)
    elif cut:
        head = ui("wiki.acquire_top_shown", shown=shown)
    else:
        head = ui("wiki.acquire_count", shown=shown)
    if not any(pcts):  # 都没有几率（商店 / 任务奖励这类）：只列来源
        return [head, *(f"· {x.replace('　', ' ')}" for x in parts)]
    rows = [head, ui("wiki.source_chance_columns")]
    for x, pm in zip(parts, pcts):
        place = x[: pm.start()].rstrip(" ,，") if pm else x
        rows.append(f"· {place.replace('　', ' ')}　{pm.group(1) if pm else '—'}")
    return rows


def intro(*names: str) -> Optional[tuple[str, list[str]]]:
    """按候选名字（页面名 / 检索名 / 英文名）查简介条目。

    Returns:
        ``(标题, 行列表)``；都查不到返回 ``None``。
    """
    if i18n.uses_tc_pack():
        return None
    # 页面名与原查询会一起传入；显式 PvP 查询不能被排在前面的普通页面别名盖掉。
    ordered_names = sorted(names, key=lambda name: not _norm(name).endswith(" pvp"))
    for name in ordered_names:
        rows = candidates(name)
        if not rows:
            continue
        chosen = _prefer_full_rank(rows)
        lines = _intro_lines(chosen["lines"], title=chosen["title"])
        if not lines:
            continue
        if chosen.get("variant") == "pvp":
            lines.append("◆ 版本：" + ("PvP variant" if i18n.is_en() else "PvP 变体"))
        if len(rows) > 1:
            hint = (
                (
                    " (includes a PvP variant; add PvP to the query)"
                    if i18n.is_en()
                    else "（含 PvP 变体，可加 PvP 查询）"
                )
                if any(r.get("variant") == "pvp" for r in rows)
                else ""
            )
            lines.append(
                "◆ 同名条目："
                + (f"{len(rows)} entries{hint}" if i18n.is_en() else f"共 {len(rows)} 条{hint}")
            )
        if i18n.is_en():
            lines = [_english_intro_line(chosen["title"], _en_line(x)) for x in lines]
        return chosen["title"], lines
    return None


_UNKNOWN_PASSIVE = re.compile(r"(?<![A-Za-z0-9_])X\s*[%×]|\|[A-Z_]+\|")


def _unique_effects(values):
    seen = set()
    unique = []
    for value in values:
        # 词序不同的同一条独立数值（如「+30% 装填速度」和「装填速度 +30%」）。
        key = " ".join(value.split()).rstrip(".。")
        if match := re.fullmatch(r"([+-]?[\d.]+%)\s+(.+)", key):
            key = f"{match[2].removeprefix('to ')} {match[1]}"
        key = key.casefold()
        if key and key not in seen:
            seen.add(key)
            unique.append(value)
    return unique


def _intro_effect(line):
    localized = _localize_effect(line)
    if not i18n.is_en() and (effect := _EFFECT_LINE.fullmatch(localized)):
        parts = _split_top(effect["val"])
        unique = _unique_effects(parts)
        if len(unique) < len(parts):
            return f"{effect['head']}：{'；'.join(unique)}"
    return localized


def _unresolved_passive(line):
    return _PH_RE.search(_COLOR_RE.sub("", line)) or _UNKNOWN_PASSIVE.search(line)


def _intro_lines(raw_lines: list[str], *, title=None) -> list[str]:
    def show(line):
        if title is None or not line.startswith(("被动：", "被动:", "Passive:", "Passive：")):
            return True
        if not _unresolved_passive(line):
            return True
        if i18n.is_en():
            # 冻结英文快照有已核对的数值时，仍允许它替换原文模板。
            translated = _english_intro_line(title, _en_line(_kvify(_localize(line))))
            return translated.startswith("◆ Passive:") and not _unresolved_passive(translated)
        return False

    return [
        row
        for x in _sanitize([str(x) for x in raw_lines])
        if show(x)
        if (line := _kvify(_localize(_intro_effect(x))))
        for row in _acquire_rows(line)
    ]


def exact_title(name: str) -> Optional[str]:
    """名字与简介数据的某个键**归一化后完全相等**时返回该条目标题（如「Balla」→「宝拉（Balla）」）。

    给 wiki 指令用：本地检索索引只有内部英文名（Zaw 部件是「tip one」），精确未中时会退到前缀模糊，
    把「Balla」错配成「Ballas 的合一众权杖」（2026-10-17 知识库审计）。简介数据的键含玩家可见英文名。
    """
    rows = candidates(name)
    return rows[0]["title"] if rows else None


@_paths.table_index("drops.json")
def _drops(d) -> tuple[dict, dict, dict, dict]:
    """drops.json 的 (items, 归一化英文名 → 原键, places, zh2en)。

    原表经 ``paths.load_json`` 与 core/drops.py、core/search.py 共享（只读，不得就地修改）。
    """
    items = _paths.table_section(d, "items")
    idx: dict[str, str] = {}
    for k in items:
        idx.setdefault(_norm(k), k)
    return items, idx, _paths.table_section(d, "places"), _paths.table_section(d, "zh2en")


def _drops_card(*names: str, limit: int = 5, format_place=None) -> Optional[tuple[str, list[str]]]:
    """知识库没收录时的兜底卡：掉落表里有来源就给「掉落来源」。

    材料 / MOD / 遗物部件这类「在哪刷」是刚需（知识库 06 只收特殊资源，
    基础材料没有条目，2026-09-24 用户实测）。掉落表也没有的（铁氧体 /
    合金板这类全图掉落的基础资源）返回 None，调用方回落纯链接。
    """
    items, idx, places, zh2en = _drops()
    if not items:
        return None
    key = ""
    for n in names:
        n = (n or "").strip()
        if not n:
            continue
        key = zh2en.get(n) or idx.get(_norm(n)) or ""
        if key:
            break
    if not key:
        return None
    sources = items.get(key)
    if not isinstance(sources, list):
        return None

    rows = []
    for row in sources:
        if not isinstance(row, (list, tuple)) or not row or not isinstance(row[0], (str, int)):
            continue
        place = str(places.get(str(row[0])) or places.get(row[0]) or "?").replace("　", " ")
        chance = row[2] if len(row) > 2 else None
        try:
            value = float(chance)
        except (TypeError, ValueError, OverflowError):
            value = -1
        if not 0 <= value <= 100:
            chance, value = None, -1
        # 先列任务节点，再按几率降序。缺失几率的来源仍可展示。
        relic = ("relic" in place.lower()) or ("遗物" in place)
        rows.append((relic, -value, place, chance))
    if not rows:
        return None

    rows.sort(key=lambda row: row[:2])
    title = (names[0] or key).strip() or key
    lines = [
        ui("wiki.drop_sources_head", count=len(rows)),
        ui("wiki.source_chance_columns"),
    ]
    for _, _, place, chance in rows[:limit]:
        if i18n.is_en():
            place = (format_place or official_place_en)(place)
        lines.append(
            f"· {place}　{chance}%"
            if chance is not None
            else ui("wiki.chance_unknown", place=place)
        )
    return title, lines


def _uses_card(*names: str, limit: int = 5) -> Optional[tuple[str, list[str]]]:
    """兜底卡之三：用制造配方反查「用途」。

    生物质 / 铁氧体 / 合金板这类**全图掉落的基础材料**既不在知识库里
    （06 只收特殊资源）、也不在 DE 掉落表里 —— 但每条配方/建造材料行都
    记着它们（2026-09-24 用户实测「wiki 生物质」不出图）。给出配方数与
    前几个产物即可让卡片有内容。
    """
    _, _, uses = _table()
    hit = None
    for n in names:
        k = _norm(n)
        if k and isinstance(uses.get(k), dict):
            hit = uses[k]
            break
    if not hit:
        return None
    prods = [str(p) for p in (hit.get("p") or [])][:limit]
    if not prods:
        return None
    title = (names[0] or prods[0]).strip() or prods[0]
    _n = hit.get("n", len(prods))
    lines = [ui("wiki.uses_crafting", count=_n)]
    lines += [f"· {str(p).replace('　', ' ')}" for p in prods]
    return title, lines


def _relics() -> tuple[dict, dict]:
    return drops.relic_tables()


def _relic_names():
    return drops.relic_identity_view()[0]


def relic_rewards(name: str) -> Optional[dict]:
    """用规范遗物键查询随包正表。"""
    key = drops.relic_lookup_key(name)
    hit = _relic_names().get(key) if key else None
    return drops.relic_tables()[0].get(hit) or None


def _relic_title_en(key: str) -> str:
    return " ".join((*_relic_parts(key), "Relic"))


def _relic_parts(key: str) -> tuple[str, str]:
    era, code = key.split()
    return era.title(), code.title() if code == "eterna" else code.upper()


def _relic_card(*names: str, limit: int = 3) -> Optional[tuple[str, list[str]]]:
    """遗物卡：三档奖励（前纪 V11 遗物这类 —— 知识库/掉落表都没有条目）。"""
    from .formatters import _rarity_display, relic_asset_name, relic_en_key, relic_reward_name

    index = _relic_names()
    hit = next((index[key] for n in names if (key := drops.relic_lookup_key(n)) in index), "")
    if not hit:
        return None
    rar = drops.relic_tables()[0].get(hit) or {}
    lines = []
    for tag in ("常见", "罕见", "稀有"):
        items = [str(x) for x in (rar.get(tag) or [])]
        if items:
            rarity_disp = _rarity_display(tag)
            item_list = (
                [relic_reward_name(x) for x in items[:limit]] if i18n.is_en() else items[:limit]
            )
            lines.append(f"· {rarity_disp}　{ui('common.list_separator').join(item_list)}")
    if not lines:
        return None
    lines.insert(0, ui("wiki.relic_rewards_head"))
    title = next((n for n in names if (n or "").strip()), hit).strip() or hit
    if i18n.is_en() and (english := relic_en_key(hit)):
        title = relic_asset_name(*_relic_parts(english))
    return title, lines


def _relic_part_card(*names: str, limit: int = 8) -> Optional[tuple[str, list[str]]]:
    """部件卡：这个部件出自哪些遗物（relic_inverse 反查）。"""
    from .formatters import _rarity_display, relic_cn, relic_reward_name

    _idx, inv = _relics()
    if not inv:
        return None
    flat = {k.replace(" ", ""): k for k in inv}
    hit = ""
    for n in names:
        k = re.sub(r"\s+", "", n or "")
        # 成品部件名（「Wisp Prime 系统」）在遗物里掉的是蓝图（「Wisp Prime 系统蓝图」）
        for cand in (k, k + "蓝图"):
            if cand and cand in flat:
                hit = flat[cand]
                break
        if not hit and i18n.is_en():
            hit = drops.relic_reward_lookup(n)
        if hit in inv:
            break
        hit = ""
    if not hit:
        hit = next((key for name in names if (key := drops.relic_reward_lookup(name)) in inv), "")
    if not hit:
        return None
    rows = inv.get(hit) or []
    if not rows:
        return None
    title = next((n for n in names if (n or "").strip()), hit).strip() or hit
    if i18n.is_en():
        title = relic_reward_name(hit)
    lines = [
        ui("wiki.found_in_relics", count=len(rows)),
        ui("wiki.relic_rarity_columns"),
    ]
    lines += [
        f"· {relic_cn(r['relic']) if i18n.is_en() else r['relic']}　{_rarity_display(r['rarity'])}"
        for r in rows[:limit]
    ]
    if " Prime" in hit:
        base = hit[: hit.index(" Prime") + len(" Prime")]
        lines.append(
            ui("wiki.farm_plan_tip", item=relic_reward_name(base) if i18n.is_en() else base)
        )
    return title, lines


def _minimal_card(*names: str) -> Optional[tuple[str, list[str]]]:
    """兜底卡：任何已解析的条目都出图（链接另发 Plain，见 main._wiki_reply）。"""
    title = next((n.strip() for n in names if (n or "").strip()), "")
    if not title:
        return None
    return title, [
        ui("wiki.minimal_status"),
        ui("wiki.minimal_footer_tip"),
    ]


_PATH_SEG_RE = re.compile(r"^(?:de:)?.*?/([^/]+)$")
_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_CODE_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]{11,}$")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


@_paths.table_index("de/name_en_zh.json")
def _title_words(table: dict) -> set:
    """从当前官方英文显示名取词，供内部类名切词。"""
    return {word for key in _paths.table_section(table, "names") for word in key.split()}


def _greedy_words(s: str) -> str:
    """无空格代码名按词表**贪心切词**（`gladiatorsetmod` → `gladiator set mod`）；切不动原样返回。"""
    words = _title_words()
    if not words:
        return s
    out, i = [], 0
    while i < len(s):
        best = ""
        for w in words:
            if len(w) <= 22 and s.startswith(w, i) and len(w) > len(best):
                best = w
        if not best:
            return s
        out.append(best)
        i += len(best)
    return " ".join(out)


def display_title(title: str) -> str:
    """标题兜底：**内部资产名 / 路径不许原样上卡面**（维护者 2026-10-19 报）。

    资料卡数据抽自知识库，KB 给资产条目的 id 是 `de:<uniqueName>`；拿不到显示名时
    标题就成了 `de:/Lotus/Types/…/Forma`、`ChromaPrimeHelmetComponent` 这类内部名。
    兜底顺序：**路径取末段**（永不显示路径）→ 驼峰拆词 → 词表贪心切词 → 首字母大写。
    官方名能查到的一律不动（本函数只处理「看起来是代码名」的形态）。
    """
    t = (title or "").strip()
    # 含中文的标题已有显示名。保留其中的斜杠和连写名称，例如「红/白/蓝」和「TennoCon」。
    if not t or _CJK_RE.search(t):
        return t
    if t.startswith(
        ("de:", "/")
    ):  # 只有整条是路径才取末段（标题里的「A/V」「Past/Future」不是路径）
        m = _PATH_SEG_RE.match(t)
        if m:
            t = m.group(1)
    head, sep, tail = t.partition("（")
    token = head.strip()
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", token):  # 多词英文名是正常显示名
        return t
    t2 = _CAMEL_RE.sub(" ", token)
    if t2 == token and _CODE_NAME_RE.match(token):
        t2 = _greedy_words(token.lower())
    return t2[:1].upper() + t2[1:] + sep + tail


def _en_title(title: str) -> str:
    """英文模式的卡片标题：「闪劫（Corufell）」取括号里的英文名；没有英文名就原样。"""
    if not _CJK_RE.search(title or ""):
        return title
    _, sep, suffix = title.rpartition("（")
    if (
        sep
        and suffix.endswith("）")
        and not _CJK_RE.search(suffix)
        and re.search(r"[A-Za-z]", suffix)
    ):
        return suffix[:-1].strip()
    for part in re.findall(r"[（(]([^）)]+)[）)]", title):
        if re.search(r"[A-Za-z]", part) and not _CJK_RE.search(part):
            return part.strip()
    return title


# ---- 英文模式：简介行的标签翻译（只换行首标签与固定术语段名；值是知识库数据，原样保留） ----
_EN_LABEL = {
    "类型": "Type",
    "定位": "Role",
    "获取": "Acquisition",
    "效果": "Effect",
    "效果（官方简中）": "Effect (official zh-CN)",
    "建造材料": "Build Materials",
    "说明": "Note",
    "简介": "Description",
    "数据": "Stats",
    "特性": "Traits",
    "属性": "Attributes",
    "总伤害": "Total Damage",
    "可交易": "Tradable",
    "商店": "Shop",
    "自带极性": "Polarity",
    "用途": "Uses",
    "技能": "Abilities",
    "被动": "Passive",
    "状态": "Status",
    "版本": "Version",
    "同名条目": "Same-Name Entries",
}
_EN_SEG = {
    "伤害": "Damage",
    "精通等级需求": "Mastery Rank",
    "精通需求": "Mastery Rank",
    "暴击几率": "Critical Chance",
    "暴击倍率": "Critical Multiplier",
    "触发几率": "Status Chance",
    "射速": "Fire Rate",
    "装填": "Reload",
    "精准度": "Accuracy",
    "弹匣": "Magazine",
    "多重射击": "Multishot",
    "扳机": "Trigger",
    "噪音": "Noise",
    "攻击范围": "Range",
    "连击持续": "Combo Duration",
    "穿透": "Punch Through",
    "生命": "Health",
    "护盾": "Shield",
    "护甲": "Armor",
    "能量": "Energy",
    "冲刺速度": "Sprint Speed",
    "紫卡倾向": "Riven Disposition",
    "切割": "Slash",
    "穿刺": "Puncture",
    "冲击": "Impact",
    "电击": "Electricity",
    "火焰": "Heat",
    "冰冻": "Cold",
    "辐射": "Radiation",
    "毒素": "Toxin",
    "病毒": "Viral",
    "腐蚀": "Corrosive",
    "毒气": "Gas",
    "爆炸": "Blast",
    "磁力": "Magnetic",
}
_EN_SEG_WHOLE = {
    "近战武器（Melee）": "Melee",
    "主武器（Primary）": "Primary",
    "副武器（Secondary）": "Secondary",
    "殁世机甲（Necramech）": "Necramech",
    "近战": "Melee",
    "手枪": "Pistol",
    "步枪": "Rifle",
    "霰弹枪": "Shotgun",
    "战甲": "Warframe",
    "弓": "Bow",
    "狙击枪": "Sniper Rifle",
    "双枪": "Dual Pistols",
    "投掷武器": "Thrown Weapon",
    "发射器": "Launcher",
}
_EN_SEG_LINES = ("数据", "属性", "特性", "总伤害", "定位")
_EN_KV_RE = re.compile(r"^◆ (效果（[^）]{1,12}）|[一-鿿]{1,6})：(.*)$")
_EN_RANK_RE = re.compile(r"^效果（满级\s*(\d+)）$")


def _en_label(label: str) -> str:
    m = _EN_RANK_RE.match(label)
    if m:
        return f"Effect (Max Rank {m.group(1)})"
    if label in _EN_LABEL:
        return _EN_LABEL[label]
    if label.startswith("效果（") and label.endswith("）"):
        return f"Effect ({label[3:-1]})"
    return label


def _en_seg(seg: str) -> str:
    t = seg.strip()
    if t in _EN_SEG_WHOLE:
        return seg.replace(t, _EN_SEG_WHOLE[t])
    for zh in sorted(_EN_SEG, key=len, reverse=True):
        if t.startswith(zh):
            rest = t[len(zh) :]
            if rest[:1] in ("：", ":"):
                rest = ": " + rest[1:].lstrip()
            elif rest[:1].isdigit() or rest[:1] in ("-", "+", "×", " ", ""):
                rest = (" " + rest.lstrip()) if rest.strip() else ""
            else:
                continue
            return seg.replace(t, _EN_SEG[zh] + rest)
    return seg


@cached_index
def _description_en() -> dict[str, str]:
    """简介与 DE 官方简中原文完全相同，才按同一语言键取英文正文。"""
    root = _paths.PKG_DATA / "de"
    try:
        zh = json.loads((root / "languages_zh.json").read_text(encoding="utf-8"))
        en = json.loads((root / "languages_en.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    pairs: dict[str, set[str]] = {}
    for key, value in zh.items():
        original = en.get(key)
        if (
            key.casefold().endswith(("desc", "description", "passiveability"))
            and isinstance(value, str)
            and isinstance(original, str)
            and original
        ):
            placeholder = r"\|[A-Z_]+\|(?=%)"
            clean = _localize(re.sub(placeholder, "X", value))
            translated = _localize(re.sub(placeholder, "X", original))
            pairs.setdefault(" ".join(clean.split()), set()).add(" ".join(translated.split()))
    return {key: next(iter(values)) for key, values in pairs.items() if len(values) == 1}


def _en_line(line: str) -> str:
    """简介行英文化：``◆ 标签：值`` → ``◆ Label: value``，固定术语段（暴击几率 …）一并换名。"""
    m = _EN_KV_RE.match(line)
    if not m:
        attack = re.fullmatch(r"攻击·(.+?)(?:·(构成|数据))?：(.+)", line)
        if attack:
            name, group, value = attack.groups()
            section = {"构成": "Damage Types", "数据": "Stats", None: "Damage"}
            value = re.sub(r"^该段伤害 ", "", value)
            return f"Attack · {name} · {section[group]}: " + "｜".join(
                map(_en_seg, value.split("｜"))
            )
        form = re.fullmatch(r"灵化形态：形态面板：(.+?)(?:｜灵化之源：(.+))?", line)
        if form:
            stats, summary = form.groups()
            values = "｜".join(map(_en_seg, stats.split("｜")))
            description = _description_en().get(" ".join((summary or "").split()))
            return f"Incarnon Form: {values}" + (f"｜{description}" if description else "")
        price = re.fullmatch(r"蓝图价：(\d+) 现金", line)
        if price:
            return f"Blueprint Cost: {price[1]} Credits"
        return line
    label, value = m.group(1), m.group(2)
    if label in ("简介", "被动"):
        value = _description_en().get(" ".join(value.split()), value)
    if label in _EN_SEG_LINES:
        if (
            label == "总伤害" and "（" in value
        ):  # 「200（冲击 96｜穿刺 68…）」：总量后括号里才是分量
            head, _, rest = value.partition("（")
            value = head + "（" + "｜".join(_en_seg(x) for x in rest.split("｜"))
        else:
            segs = [_en_seg(x) for x in value.split("｜")]
            value = "｜".join(x for i, x in enumerate(segs) if i == 0 or x != segs[i - 1])
        value = re.sub(r"(\d)\s*秒", r"\1 s", value)
        value = re.sub(r"(\d)\s*米", r"\1 m", value)
    return f"◆ {_en_label(label)}: {value}"


def _english_intro_data() -> dict:
    return _VIEW.get().english


def _english_intro_line(title: str, line: str) -> str:
    data = _english_intro_data()
    scoped = data.get("cards", {}).get(title, {})
    result = scoped.get(line) or data.get("lines", {}).get(line) or line
    if result.startswith(("◆ Effect:", "◆ Effect (")):
        head, sep, value = result.partition(": ")
        result = head + sep + "｜".join(_en_seg(part) for part in value.split("｜"))
    if result.startswith("◆ Effect (0 级): "):
        return "◆ Effect (Rank 0): " + result.removeprefix("◆ Effect (0 级): ")
    if result.startswith("◆ Effect (效果): "):
        return "◆ Effect: " + result.removeprefix("◆ Effect (效果): ")
    return result


_FIELD_EN = {
    "primary": "主武器",
    "secondary": "副武器",
    "melee": "近战",
    "rifle": "步枪",
    "shotgun": "霰弹枪",
    "pistol": "手枪",
    "warframe": "战甲",
    "common": "常见",
    "uncommon": "罕见",
    "rare": "稀有",
    "legendary": "传说",
    "primary arcane": "主要赋能",
    "secondary arcane": "次要赋能",
    "melee arcane": "近战赋能",
}
_EFFECT_FIELDS = {
    "base_dmg": ("伤害", "Damage"),
    "crit_chance": ("暴击几率", "Critical Chance"),
    "crit_dmg": ("暴击伤害", "Critical Damage"),
    "status_chance": ("触发几率", "Status Chance"),
    "status_dmg": ("触发伤害", "Status Damage"),
    "multishot": ("多重射击", "Multishot"),
    "fire_rate": ("射速", "Fire Rate"),
    "reload_pct": ("装填速度", "Reload Speed"),
    "magazine_pct": ("弹匣容量", "Magazine Capacity"),
    "status_duration": ("触发持续时间", "Status Duration"),
    "heavy_windup": ("重击准备速度", "Heavy Attack Wind Up Speed"),
    "headshot_bonus": ("爆头倍率", "Headshot Multiplier"),
    "heavy_dmg": ("重击伤害", "Heavy Attack Damage"),
    "crit_per_combo": ("每倍连击数的暴击几率", "Critical Chance per Combo Multiplier"),
    "status_per_combo": ("每倍连击数的触发几率", "Status Chance per Combo Multiplier"),
    "dmg_per_status": ("每种异常状态的近战伤害", "Melee Damage per Status Type"),
    "throw_dmg": ("连续投掷伤害", "Consecutive Throw Damage"),
    "punch_through": ("穿透", "Punch Through"),
    "combo_duration": ("连击持续时间", "Combo Duration"),
    "initial_combo": ("初始连击数", "Initial Combo"),
    "heavy_crit_mult": ("重击暴击几率倍率", "Heavy Attack Critical Chance Multiplier"),
    "throw_max_stacks": ("连续投掷叠加上限", "Max Consecutive Throw Stacks"),
}
_EFFECT_UNITS = {
    "punch_through": ("+g", " 米", " m"),
    "combo_duration": ("+g", " 秒", " s"),
    "initial_combo": ("+g", "", ""),
    "heavy_crit_mult": ("g", " 倍", "×"),
    "throw_max_stacks": ("g", " 层", " stacks"),
}
_CONDITION_TRIGGERS = {
    "on kill": "击杀时",
    "on headshot kill": "爆头击杀时",
    "on precision headshot kill": "精准爆头击杀时",
}
_EFFECT_STAT_EN = {en.casefold(): zh for zh, en in _EFFECT_FIELDS.values()}
_EFFECT_STAT_EN.update({"to headshot multiplier": "爆头倍率", "weapon recoil": "武器后坐力"})


def _field(zh, en, value):
    return f"◆ {zh}：{value}" if not i18n.is_en() else f"◆ {en}: {value}"


def _stat_label(value):
    return value if i18n.is_en() else _FIELD_EN.get(str(value).casefold(), value)


def _effect_translation(text):
    return _effect_zh().get(_norm(text)) or _effect_zh().get(_norm(tidy_effect_text(text)))


def _translate_condition(text):
    if translated := _effect_translation(text):
        return translated
    trigger, colon, body = text.partition(":")
    if colon and (label := _CONDITION_TRIGGERS.get(trigger.casefold())):
        return f"{label}：{_translate_condition(body.strip())}"
    parts = re.split(r"(?<=\.)\s+", text)
    if len(parts) > 1:
        return " ".join(map(_translate_condition, parts)).replace("。 ", "。")
    if value := re.fullmatch(r"([+-]?[\d.]+%) (.+?) for ([\d.]+)\s*s\.?", text, re.I):
        if label := _EFFECT_STAT_EN.get(value[2].casefold()):
            return f"{label} {value[1]}，持续 {value[3]} 秒。"
    if stacks := re.fullmatch(r"Stacks up to (\d+)x\.?", text, re.I):
        return f"最多叠加 {stacks[1]} 层。"
    if value := re.fullmatch(r"([+-]?[\d.]+%) (.+?)\.?", text):
        if label := _EFFECT_STAT_EN.get(value[2].casefold()):
            return f"{label} {value[1]}"
    return text


def _conditional_effects(effects, *, separate=False):
    values = []
    for raw in effects.get("conditional") or ():
        if not isinstance(raw, str):
            continue
        raw = raw.replace("\\n", "\n")
        lines = raw.splitlines()
        text = " ".join(raw.split())
        # 先匹配整条译文，再考虑结构化语法；保留换行表达的独立数值。
        if not i18n.is_en() and (translated := _effect_translation(text)):
            values.append(translated)
            continue
        if separate and len(lines) > 1 and lines[0].strip().endswith(":"):
            chunks = [" ".join(lines[:2]), *lines[2:]]
        else:
            chunks = [text]
        for chunk in chunks:
            chunk = " ".join(chunk.split())
            if chunk:
                values.append(
                    chunk.removesuffix(".") if i18n.is_en() else _translate_condition(chunk)
                )
    return values


def _constant_effects(effects):
    values = []
    for key, (zh, en) in _EFFECT_FIELDS.items():
        if isinstance(value := effects.get(key), (int, float)):
            spec, zh_unit, en_unit = _EFFECT_UNITS.get(key, ("+g", "%", "%"))
            number = format(value, spec)
            values.append(f"{en} {number}{en_unit}" if i18n.is_en() else f"{zh} {number}{zh_unit}")
    for key in ("elements", "physical", "physical_convert"):
        for element, value in (effects.get(key) or {}).items():
            en = element.title()
            zh = dc.TYPE_ZH.get(element, en)
            elem_disp = en if i18n.is_en() else zh
            if key == "physical_convert":
                values.append(ui("wiki.effect_convert", value=f"{value:g}", element=elem_disp))
            else:
                values.append(f"{elem_disp} {value:+g}%")
    if faction := effects.get("faction_of"):
        zh = dc.FACTION_ZH.get(faction, faction)
        fac_disp = faction if i18n.is_en() else zh
        if multiplier := effects.get("faction_mul"):
            values.append(ui("wiki.effect_faction_mul", faction=fac_disp, value=f"{multiplier:g}"))
        elif isinstance(value := effects.get("faction_dmg"), (int, float)):
            values.append(ui("wiki.effect_faction_dmg", faction=fac_disp, value=f"{value:+g}"))
    if note := effects.get("note"):
        values.append(note if i18n.is_en() else _translate_condition(note))
    return values


@_paths.table_index("de/languages_zh.json", "de/languages_en.json")
def _exact_english_labels(zh, en):
    names = {}
    for key, value in zh.items():
        translation = en.get(key)
        if not isinstance(value, str) or not isinstance(translation, str):
            continue
        if len(value) <= 36 and 0 < len(translation) <= 100:
            names.setdefault(value, set()).add(translation)
    return {name: next(iter(values)) for name, values in names.items() if len(values) == 1}


def official_place_en(place):
    labels = _exact_english_labels()

    def translate_bounty(match):
        name = match["place"]
        return match["level"] + labels.get(name, name) + " Bounty"

    parts = drops.place_en(place).split(" · ")
    return " · ".join(
        labels.get(
            part,
            re.sub(
                r"(?P<level>\bLevel\s+\d+\s*-\s*\d+\s+)(?P<place>[\u3400-\u9fff]+) Bounty\b",
                translate_bounty,
                part,
            ),
        )
        for part in parts
    )


def structured_english_name(name):
    if key := drops.relic_lookup_key(name):
        return _relic_title_en(key)
    key = _drops()[3].get(name) or _drops()[3].get(name.replace(" ", ""))
    if key:
        return key.removesuffix(" blueprint").title()
    return _exact_english_labels().get(name, "")


def _weapon_lines(row, stat_label):
    lines = []
    group = row.get("type")
    parts = [
        stat_label(x) for x in (row.get("category"), group) if isinstance(x, str) and x.strip()
    ]
    if parts:
        lines.append(ui("wiki.field_category", value=" · ".join(parts)))
    mastery = row.get("masteryReq", row.get("mastery_rank", row.get("mastery")))
    if isinstance(mastery, (int, float)):
        lines.append(ui("wiki.field_mastery", value=mastery))
    attack = next((a for a in row.get("attacks") or () if isinstance(a, dict) and a), {})
    crit, mult, status, speed = (
        attack.get(k) for k in ("crit_chance", "crit_mult", "status_chance", "speed")
    )
    if isinstance(crit, (int, float)) and isinstance(mult, (int, float)):
        lines.append(ui("wiki.field_crit", value=f"{crit:g}% ×{mult:g}"))
    if isinstance(status, (int, float)):
        lines.append(ui("wiki.field_status", value=f"{status:g}%"))
    if isinstance(speed, (int, float)) and group != "Melee":
        lines.append(ui("wiki.field_fire_rate", value=speed))
    return lines


def _stats_card(row, kind):
    name = row["name"] if i18n.is_en() else (row.get("zh") or row["name"])
    if kind == "weapon":
        return name, _weapon_lines(row, _stat_label)
    rank = row.get("max_rank")
    lines = []
    if kind == "mod":
        compat, polarity = row.get("compat"), row.get("polarity")
        if compat:
            lines.append(_field("类型", "Type", _stat_label(compat)))
        if polarity:
            lines.append(_field("极性", "Polarity", f"⟦pol:{polarity}⟧ {polarity.title()}"))
        base, maximum = row.get("base_drain"), row.get("drain_at_max")
        if base is not None and maximum is not None and rank is not None:
            lines.append(
                _field(
                    "需求",
                    "Requirements",
                    ui("wiki.mod_requirements", base=base, rank=rank, maximum=maximum),
                )
            )
            rank_line = False
        else:
            rank_line = rank is not None
    else:
        rank_line = rank is not None
        lines.append(_field("类型", "Type", _stat_label(row.get("type") or "Arcane")))
        if row.get("rarity"):
            lines.append(_field("稀有度", "Rarity", _stat_label(row["rarity"])))
    if rank_line:
        lines.append(_field("满级", "Max Rank", rank))
    effects = row.get("effects") or {}
    values = _unique_effects(
        [*_constant_effects(effects), *_conditional_effects(effects, separate=True)]
    )
    if values:
        field = (
            ("效果", "Effect")
            if rank is None
            else (f"效果（满级 {rank}）", f"Effect (Max Rank {rank})")
        )
        lines.append(_field(*field, "｜".join(values)))
    return name, lines


@_paths.table_index(
    "de/name_zh.json", "de/name_en.json", "de/languages_zh.json", "de/languages_en.json"
)
def _official_cards(zh, en, langs_zh, langs_en):
    suits_prefix = "/Lotus/Language/Suits/"
    primes_prefix = "/Lotus/Language/Primes/"
    suit_labels = {key.casefold(): key for key in langs_en if key.startswith(suits_prefix)}
    language_names = {}
    for key, z in langs_zh.items():
        if not key.endswith("Name") or not isinstance(z, str):
            continue
        desc = key[:-4] + "Desc"
        e = langs_en.get(key)
        if not all(isinstance(table.get(desc), str) for table in (langs_zh, langs_en)):
            continue
        if isinstance(e, str):
            language_names.setdefault((z, e), []).append(key)
    result = {}
    for asset, z in zh.items():
        e = en.get(asset)
        if not isinstance(z, str) or not isinstance(e, str):
            continue
        labels = language_names.get((z, e), ())
        desc = None
        suit = False
        suit_asset = re.fullmatch(r"(/lotus/powersuits/([^/]+))/([^/]+)", asset)
        if suit_asset:
            root, family, leaf = suit_asset.groups()
            base = en.get(f"{root}/{family}")
            suit = leaf == family or any(
                base
                and e == f"{base} {variant}"
                and leaf in (family + variant.lower(), _norm(e).replace(" ", ""))
                for variant in ("Prime", "Umbra")
            )
            if not suit:
                # 内部资产名可以与显示名不同。使用精确的本体名称和双语描述键。
                stem = _norm(e).replace(" ", "")
                suit_name = f"{suits_prefix}{stem}Name".casefold()
                body_names = {
                    suit_name,
                    f"{primes_prefix}{stem}Name".casefold(),
                    f"{primes_prefix}{stem}SuitName".casefold(),
                }
                suit = any(key.casefold() in body_names for key in labels)
                if not suit and leaf.endswith("suit"):
                    # 双形态资产的名称键按显示名编排，描述键按各自资产名编排。
                    name_key = suit_labels.get(suit_name)
                    desc_key = suit_labels.get(f"{suits_prefix}{leaf}Desc".casefold())
                    if (
                        name_key
                        and desc_key
                        and (langs_zh.get(name_key), langs_en[name_key]) == (z, e)
                        and all(
                            isinstance(table.get(desc_key), str) for table in (langs_zh, langs_en)
                        )
                    ):
                        suit, desc = True, desc_key
        arcane = any(
            group in asset
            for group in (
                "/arcanes/",
                "/enhancements/",
                "/cosmeticenhancers/",
            )
        )
        if not (suit or arcane):
            continue
        if desc is None:
            prefixes = (suits_prefix, primes_prefix) if suit else ("/Lotus/Language/",)
            keys = [key for key in labels if key.startswith(prefixes)]
            if len(keys) == 1:
                desc = keys[0][:-4] + "Desc"
        pair = (langs_zh[desc], langs_en[desc]) if desc is not None else ("", "")
        row = (z, e, suit, pair)
        for key in (_norm(z), _norm(e)):
            result.setdefault(key, set()).add(row)
    return {key: next(iter(rows)) for key, rows in result.items() if len(rows) == 1}


def structured_card(*names):
    """按精确资产身份选择随包数值，再查遗物和掉落。"""
    for name in filter(None, names):
        for kind, lookup in (
            ("mod", dc.find_mod_exact),
            ("arcane", lambda q: dc.find_arcane(q, exact=True)),
            ("weapon", dc.find_weapon_exact),
        ):
            if row := lookup(name):
                return _stats_card(row, kind)
        if row := _official_cards().get(_norm(name)):
            zh, en, suit, pair = row
            title = en if i18n.is_en() else zh
            lines = [
                _field(
                    "类别",
                    "Category",
                    ui("wiki.kind_warframe" if suit else "wiki.kind_arcane"),
                )
            ]
            desc = pair[1] if i18n.is_en() else pair[0]
            if desc and not re.search(r"\|[A-Z_]+\|", desc):
                lines.append(_field("简介", "Description", " ".join(desc.split())))
            return title, lines
    return loot_card(*names)


def loot_card(*names, format_place=None):
    """从同一遗物、奖励或掉落物身份生成来源卡。"""
    if relic := _relic_card(*names):
        return relic
    part = _relic_part_card(*names, limit=3)
    sources = _drops_card(*names, limit=3, format_place=format_place)
    if part and sources:
        return part[0], [*part[1], *sources[1]]
    return part or sources


def card_for(*names: str) -> Optional[tuple[str, list[str]]]:
    """卡片入口：知识库 → 掉落表 → 配方用途 → 遗物 → 兜底（**永远有卡**）。

    用户口径（2026-09-25）：「正常情况下无论什么内容都得绘制」——命中条目时
    哪怕本地没有简介数据，也要出一张只含名字的卡（链接另发 Plain）。
    """
    if i18n.uses_tc_pack():
        return None
    card = intro(*names) or structured_card(*names) or _uses_card(*names) or _minimal_card(*names)
    return (localized_title(card[0]), card[1]) if card else None


def localized_title(title):
    title = display_title(title)
    if i18n.is_en():
        title = _en_title(title)
        return _english_intro_data().get("titles", {}).get(title, title)
    return title


def _is_variant_title(title: str, base_cmp: str) -> bool:
    """标题是否为基体的**变体**（「Nekros Prime」；排除「Nekros Prime 摇头娃娃」）。

    中文段 / 英文段分开判：任一段剥掉变体 token 后**恰好等于**基体名即算变体。
    """
    zh = re.split(r"[（(]", title, maxsplit=1)[0]
    for part in [zh, *re.findall(r"[（(]([^）)]+)[）)]", title)]:
        n = matching.normalize(part)
        if n and n != base_cmp and matching.strip_variant_norm(n) == base_cmp:
            return True
    return False


def variants(base_name: str, limit: int = 6) -> list[str]:
    """基体名 → 变体条目名列表（知识库里同前缀的**变体**条目）。

    ``Nekros`` → ``['Nekros Prime']``；``布莱顿`` → ``['布莱顿 Prime', …]``。
    查询没指明变体时，卡片在本体介绍后补一行「变体：…」（2026-09-24 用户口径）。
    只收真正的变体（剥掉变体 token 后与基体同名前缀，词表见 core.matching）——
    知识库还有大量同前缀的外观/装饰条目（「Nekros 迅捷站姿」这类），
    不过滤会把变体行冲掉（2026-09-24 实测）。
    """
    entries, keys, _ = _table()
    base = _norm(base_name)
    if not base:
        return []
    base_cmp = matching.normalize(base_name)
    self_i = keys.get(base)  # 整名键（中文名 + 英文名）会命中条目自身
    out: list[str] = []
    self_indices = {self_i} if isinstance(self_i, int) else set(self_i or [])
    for k, value in keys.items():
        if not k.startswith(base + " "):
            continue
        for i in [value] if isinstance(value, int) else value:
            if i in self_indices or not isinstance(i, int) or not 0 <= i < len(entries):
                continue
            title = str(entries[i][0])
            if _is_variant_title(title, base_cmp) and title not in out:
                out.append(title)
    return out[:limit]
