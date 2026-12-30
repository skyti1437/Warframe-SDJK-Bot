"""沉沦之地的类型、目标与官方文本。"""

from __future__ import annotations

from functools import lru_cache

from .. import i18n
from ..game_terms import language_term

from .conquests import DESCENT_TYPES
from .language import _language_text_for, _norm_key
from .tables import _load_file
from .times import _current_entry, _iso_of


# ---------------------------------------------------------------------------
# 沉沦之地（炼狱塔）：内部代码 -> 官方简中（★ 2026-09-27 §二）
# ---------------------------------------------------------------------------
# 旧结论「DE 没有给这些代码的官方中文名」是**错的**：`/Lotus/Language/CircleOfHell/`
# 官方有 **268** 键（含 68 个 `CoHChallenge*`），本轮 21 层里 20 层都能查到。
# 之所以以前落英文，是因为**本地 36k 表没收录这个命名空间**，而不是 DE 没给 ——
# 现在 `zh_ext.json` 已覆盖（见 scripts/build_zh_ext.py）。
#
# 解析优先级（对本轮实测的 8 级）：
#   ① 剥 `NC_` 前缀再试（NC_SecuritySpin -> SecuritySpin）
#   ② `CoHChallenge{code}`
#   ③ `CoHChallengeEximus{code}`      ← Eximus 家族（HardShell/PowerHouse/ToxicFire …）
#   ④ `CoHChallenge{code}Only`        ← Manics -> ManicsOnly
#   ⑤ `CoH{code}Desc`                 ← MineField / SecuritySpin / SlipAndSlide
#   ⑥ `CoHProtoframe{code}`           ← Devil / Harrow / Wisp
#   ⑦ 双向子串兜底（归一化：大小写不敏感、去 `-`/`_`/空格；并列歧义 ⇒ 判不可靠）
#   ⑧ 皆无 ⇒ 返回空串，调用方回落英文 + 卡面注脚（**不硬编译名**）
#
# ⚠️ 官方键与内部代码**不是处处一字对应**（`FireChain` 的键是 `CoHChallengeFirechain`、
#    `JumpSmash` 是 `CoHChallengeJumpsmash`、DE 把 `Arbitration` 拼成 `Arbitation`），
#    所以比对一律走归一化；命中后再核语义，**不套近似键**。
_COH_NS = "/Lotus/Language/CircleOfHell"

# 键尾的「族前缀」：归一化后先剥掉再比对，让 `fierytrail` 能对上
# `CoHChallengeFieryTrail`、`escapist` 能对上 `CoHEscapist`。
# 顺序=从长到短（先剥长前缀，避免 `cohchallenge` 被 `coh` 抢先剥掉）。
_COH_FAMILIES = ("cohchallengeeximus", "cohchallenge", "cohprotoframe", "cohgamemode", "coh")


def _coh_stem(tail: str) -> str:
    """键尾去掉族前缀后的「词干」（用于子串兜底）。"""
    n = _norm_key(tail)
    for p in _COH_FAMILIES:
        if n.startswith(p):
            return n[len(p) :]
    return n


@lru_cache(maxsize=1)
def _coh_index() -> dict:
    """用完整的随包 CircleOfHell 索引识别官方键，两种语言共用。"""
    table = _load_file("zh_ext.json") or {}
    out: dict = {}
    for path, val in table.items():
        if not (
            isinstance(path, str)
            and isinstance(val, str)
            and path.startswith(_COH_NS + "/")
            and val
        ):
            continue
        out.setdefault(_norm_key(path[len(_COH_NS) + 1 :]), (path, val))
    return out


def _coh_by_tail(tail: str) -> tuple[str, str]:
    """按归一化键尾取 ``(完整路径, 中文)``；未命中返回 ``("", "")``。"""
    return _coh_index().get(_norm_key(tail), ("", ""))


@lru_cache(maxsize=1024)
def _coh_by_substring(code: str) -> tuple[str, str]:
    """⑦ 双向子串兜底：取**最长交集**且**取值唯一**的键，否则判不可靠返回空。

    例：``FieryTrailRollers`` -> 与 ``CoHChallengeFieryTrail`` 共享 10 个字符、
    与 ``CoHChallengeRollers`` 共享 7 个 ⇒ 取前者（防火道）。
    并列且取值不同时**不猜**（宁可留英文，也不给错名）。
    """
    needle = _norm_key(code)
    if len(needle) < 4:
        return ("", "")
    scored: list[tuple[int, str, str]] = []
    for tail, (path, val) in _coh_index().items():
        stem = _coh_stem(tail)
        if len(stem) < 4:
            continue
        if needle == stem:
            score = 10_000 + len(stem)
        elif needle in stem or stem in needle:
            score = min(len(needle), len(stem))
        else:
            continue
        scored.append((score, path, val))
    if not scored:
        return ("", "")
    scored.sort(key=lambda t: -t[0])
    top = [t for t in scored if t[0] == scored[0][0]]
    if len({t[2] for t in top}) > 1:  # 并列歧义 ⇒ 不猜
        return ("", "")
    return (top[0][1], top[0][2])


# 显式别名：官方键与内部代码**语义同、字面不同**的那几个 —— 算法推不出来，
# 只能人工登记。依据 = 参考卡实机核对过的中文与 CircleOfHell 官方值逐字相等
# ⇒ 由此反查出官方键。**测试会对着官方表复算这一步**（键必须存在、取值必须一致）。
_DESCENT_GOAL_KEY = {
    "BasicBreakTargets": "CoHGamemodeDestroyTargets",  # 摧毁全息球
    "BasicLootCreatures": "CoHCreaturesLoot",  # 贪囤断肢劫掠
    "BasicLoot": "CoHGamemodeCollectionBasic",  # 掠夺
    "BasicMimics": "CoHLootMimicDesc",  # 打开容器
    "BasicRace": "CoHGamemodeRace",  # 时间试炼
    "HeadShotsOnly": "CoHChallengeWeakpointsOnly",  # 只有弱点才会受到伤害
    # 词序被 DE 调换 ⇒ 双向子串够不着（hordeweakpoints vs weakpointhorde），只能登记
    "HordeWeakpoints": "CoHChallengeWeakpointHorde",  # 弱点敌群
    "Escapist": "CoHEscapist",  # 秘密撤离
}

_DESCENT_TYPE_KEY = {
    "DT_INFESTED_SALVAGE": "CoHGamemodePurify",  # 净化
    "DT_CAPTURE": "CoHGamemode99Capture",  # 传承种捕获
    "DT_PRESURE_GAUGE": "CoHGamemodeMeltdown",  # 压力锅
    "DT_SABOTAGE_HIVE": "CoHGamemodeHive",  # 清巢
    "DT_LOOT_CREATURES": "CoHCreaturesLoot",  # 贪囤断肢劫掠
    "DT_SHRINE_DEFENSE": "CoHGamemodeShrineDefense",  # 祈运坛防御
    "DT_MOVING_INTERCEPTION": "CoHGamemodeMobileInterception",  # 移动拦截
    "DT_TIME_TRIAL": "CoHGamemodeRace",  # 时间试炼
    "DT_BREAK_TARGETS": "CoHGamemodeDestroyTargets",  # 摧毁全息球
    "DT_LOOT": "CoHGamemodeLootRoom",  # 掠夺
    "DT_RACE": "CoHGamemodeRace",  # 时间试炼
    # ★ 2026-09-28 §二 本轮新登记的 4 条（算法拼键拼不出：模式名与代码不同字面）
    "DT_SABOTAGE_DEFENSE": "CoHGamemodeDefense",  # 防御（wiki 本周第 4 层 = Defense）
    "DT_INTERCEPTION": "CoHGamemodeMobileInterception",  # 移动拦截（wiki = Mobile Interception）
    "DT_NETRACELLS": "CoHGamemodeKeyTarget",  # 消灭目标（wiki = Targeted Elimination）
    # ⚠️ DT_MIMICS 的官方键**不带 `CoHGamemode` 前缀**（是 `CoHMimicsLoot`）——
    #    这是审计 2026-09-28 新找到的键，正是第 11 层「歼灭」错槽的正解。
    "DT_MIMICS": "CoHMimicsLoot",  # 掠夺轮盘（wiki = Plunder Roulette）
}

# 少数目标的官方键**不在 CircleOfHell 命名空间**（按 code 推不出来）⇒ 登记完整路径。
# ★ `VoidAberration`（2026-09-28 §三）：键在 `Conquest/Condition_*`（科研「风险」族）
#   = **吸血界影**。两重独立来源对得上：字面 = 吸血(Vampyric) + 界影(Liminus)，
#   且 wiki `The Descendia` 本周第 10 层挑战名正是 **Vampyric Liminus**。
#   ⚠ 但仍存疑：官方 Desc 写「双衍王境**界影**」、键落在 `Condition_*`（科研风险）族，
#   不是沉沦之地自己的命名空间 ⇒ **采纳 + 卡面注脚标明来源，待实机确认**。
_DESCENT_GOAL_EXTERNAL = {
    "VoidAberration": "/Lotus/Language/Conquest/Condition_VoidAberration",
}

# 需要卡面注脚提示「来源存疑」的目标代码（见上面 ⚠）。剥 `NC_` 前/后都要覆盖。
DESCENT_GOAL_CAVEAT = frozenset({"VoidAberration", "NC_VoidAberration"})

# 官方**确实没有**键的（实测 CircleOfHell 268 键里查无、wiki 亦未收录）⇒ 卡面留英文 + 注脚。
# ★ 2026-09-28 §二：本轮把 `DT_SABOTAGE_DEFENSE` / `DT_INTERCEPTION` / `DT_NETRACELLS` /
#   `DT_MIMICS` 从下面移出（它们**有官方键**，只是原先没找到）；`DT_BOSS` 也移出
#   （改走官方任务类型表 `missionTypes.json` → `mission_types_zh.json`，`assassination` = 刺杀）。
#   命中数 4 → **1**（只剩 `DT_UNIQUE`）。
DESCENT_TYPE_NO_KEY = frozenset({"DT_UNIQUE"})

# ★ 2026-09-28 §三：目标族原本的 `{VoidAberration, NC_VoidAberration}` 已**清空**
#   （两个代码都接到了官方键 `Conquest/Condition_VoidAberration` = 吸血界影）。
DESCENT_GOAL_NO_KEY: frozenset[str] = frozenset()


def _descent_code_variants(code: str) -> list[str]:
    """① 候选代码：原样 + 剥 ``NC_`` 前缀（顺序即优先级，剥过的那份在后）。"""
    out = [code]
    if code.upper().startswith("NC_") and len(code) > 3:
        out.append(code[3:])
    return out


def _coh_goal(code: str) -> tuple[str, str]:
    """②~⑧：沉沦之地**目标列**（``Challenge`` 代码）-> ``(官方键, 中文)``。"""
    variants = _descent_code_variants(code)
    # ②~⑥ 按模式拼键（归一化精确匹配）
    for base in variants:
        for pat in (
            "CoHProtoframe{0}",
            "CoHChallenge{0}",
            "CoHChallengeEximus{0}",
            "CoHChallenge{0}Only",
            "CoH{0}Desc",
        ):
            hit = _coh_by_tail(pat.format(base))
            if hit[0]:
                return hit
    # 显式别名（推导不出来的语义映射；键名写死，测试断言「键在 + 值等于卡面值」）
    for base in variants:
        alias = _DESCENT_GOAL_KEY.get(base)
        if alias:
            hit = _coh_by_tail(alias)
            if hit[0]:
                return hit
    # 键不在 CircleOfHell 命名空间的少数几个（登记了完整路径，值从运行期词表取）
    for base in variants:
        ext = _DESCENT_GOAL_EXTERNAL.get(base)
        if ext:
            zh = _language_text_for(ext, "zh")
            if zh:
                return (ext, zh)
    # ⑦ 双向子串兜底
    for base in variants:
        hit = _coh_by_substring(base)
        if hit[0]:
            return hit
    return ("", "")


def _coh_type(code: str) -> tuple[str, str]:
    """沉沦之地**任务类型列**（``DT_*``）-> ``(官方键, 中文)``。

    ``DT_*`` 是 DE 的层模式代码，和 CircleOfHell 键同样不是一字对应
    （``DT_INFESTED_SALVAGE`` -> ``CoHGamemodePurify``、``DT_PRESURE_GAUGE``
     -> ``CoHGamemodeMeltdown``），所以**先试按词拼键、再走显式别名表**；
    别名表里的每一项都由测试对着官方表复算。
    """
    if code in DESCENT_TYPE_NO_KEY:
        return ("", "")
    body = code[3:] if code.startswith("DT_") else code
    words = [w for w in body.split("_") if w]
    if words:
        hit = _coh_by_tail("CoHGamemode" + "".join(w.capitalize() for w in words))
        if hit[0]:
            return hit
    alias = _DESCENT_TYPE_KEY.get(code)
    if alias:
        hit = _coh_by_tail(alias)
        if hit[0]:
            return hit
    return ("", "")


_DESCENT_SANCTUARIES_EN = {
    f"{_COH_NS}/CoHProtoframeWisp": "Marie's Sanctuary",
    f"{_COH_NS}/CoHProtoframeHarrow": "Lyon's Sanctuary",
}


def descent_goal_official(code: str) -> tuple[str, str]:
    """沉沦之地目标列：官方键与当前语言的官方值。"""
    if not code or code in DESCENT_GOAL_NO_KEY:
        return ("", "")
    key, zh = _coh_goal(code)
    if i18n.uses_tc_pack() and key:
        return key, language_term(key).text
    if i18n.is_en():
        return key, _language_text_for(key, "en") or _DESCENT_SANCTUARIES_EN.get(key, "")
    return key, zh


def descent_type_official(code: str) -> tuple[str, str]:
    """沉沦之地任务类型列：官方键与当前语言的官方值。"""
    key, zh = _coh_type(code or "")
    if i18n.uses_tc_pack() and key:
        return key, language_term(key).text
    return key, _language_text_for(key, "en") if i18n.is_en() else zh


def descent_goal_zh(code: str) -> str:
    """目标列的当前语言官方名称（缺值时由调用方兜底）。"""
    return descent_goal_official(code)[1]


def descent_type_zh(code: str) -> str:
    """任务类型列的当前语言官方名称（缺值时由调用方兜底）。"""
    return descent_type_official(code)[1]


def _parse_descendia(entries: list[dict], now_ms: int) -> dict:
    """沉沦之地（炼狱塔）：DE ``Descents``，每周一轮、每轮 21 层（DevilTower）。

    每层给 ``Type``（任务类型，DT_*，见 :data:`DESCENT_TYPES`）与 ``Challenge``
    （该层的挑战/复杂化代码）。这两族代码**官方都有简中**（``/Lotus/Language/
    CircleOfHell/``，268 键），由 :func:`descent_type_zh` / :func:`descent_goal_zh`
    按 8 级优先级解析；只有 ``VoidAberration`` 一族与 DT_BOSS / DT_NETRACELLS /
    DT_SABOTAGE_DEFENSE / DT_UNIQUE 实测官方无键，按内部代码原样带出、卡面加注脚。
    """
    cur = _current_entry(entries, now_ms)
    if not cur:
        return {}
    chs = []
    for c in cur.get("Challenges") or []:
        chs.append(
            {
                "index": c.get("Index"),
                "Type": (c.get("Type") or "").strip(),
                "type": DESCENT_TYPES.get(
                    (c.get("Type") or "").strip(), (c.get("Type") or "").strip()
                ),
                "code": (c.get("Challenge") or "").strip(),
            }
        )
    return {
        "activation": _iso_of(cur, "Activation"),
        "expiry": _iso_of(cur, "Expiry"),
        "challenges": chs,
    }
