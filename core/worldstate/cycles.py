"""平原、双衍和扎里曼周期。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from .. import i18n

from .times import _fmt_left, _iso


def earth_cycle(cetus: dict) -> dict:
    """地球昼夜 —— 与夜灵平野**共用一个周期**，不是另算的 8 小时循环。

    依据：browse.wf/live 把这两者画在**同一行**（"夜灵平野 / 地球"，挂同一个
    expiry 徽章）；夜灵平野本就位于地球，自转相位天然一致。

    ⚠️ 旧实现自己走 ``(now_s % 28800)`` 的 8 小时循环（4h 白天 / 4h 夜晚），
       于是同一张卡上会同时出现「夜灵平野：白天 剩 1h8m」和
       「地球：夜晚 剩 3h39m」——两条自相矛盾的记录，实测与 browse.wf 对不上。
    """
    if cetus.get("state") not in ("day", "night"):
        return {}
    return {
        "state": cetus["state"],
        "isDay": cetus["state"] == "day",
        "expiry": cetus.get("expiry", ""),
        "timeLeft": cetus.get("timeLeft", ""),
    }


# 夜灵平野 / 赏金周期：150 分钟（100 分钟白天 + 50 分钟夜晚）
CETUS_PERIOD_S = 9000

CETUS_NIGHT_MS = 50 * 60_000


def cetus_cycle(bounty_end_ms: Optional[int], now_ms: int) -> dict:
    """夜灵平野：希图斯赏金截止 = 当前期相结束；剩 >50 分钟为白天。

    与 browse.wf 的 ``cycleNightStart = bountyExpiry - 50min`` 一致。
    ⚠️ 不要对 expiry 做「截断到分钟」：DE 下发的是毫秒级（如 ``...:44.656``），
       截断会平白引入最多 59 秒误差，卡面倒计时与游戏内 / browse.wf 就对不上。
    """
    if bounty_end_ms is None:
        return {}
    period = CETUS_PERIOD_S * 1000
    remaining = (bounty_end_ms - now_ms) % period or period
    day = remaining > CETUS_NIGHT_MS
    left = remaining - CETUS_NIGHT_MS if day else remaining
    return {
        "state": "day" if day else "night",
        "isDay": day,
        "expiry": _iso(now_ms + left),
        "timeLeft": _fmt_left(left),
    }


def vallis_cycle(now_ms: int) -> dict:
    loop, cold = 1600, 1200  # 26min40s 循环：冷 20min / 暖 6min40s
    epoch = int(datetime(2026, 2, 4, 19, 46, 48, tzinfo=timezone.utc).timestamp() * 1000)
    since = (now_ms - epoch) % (loop * 1000)
    to_full = loop * 1000 - since
    warm = to_full > cold * 1000  # 暖期在循环尾段
    left = to_full - cold * 1000 if warm else to_full
    return {
        "state": "warm" if warm else "cold",
        "isWarm": warm,
        "expiry": _iso(now_ms + left),
        "timeLeft": _fmt_left(left),
    }


# 双衍王境情绪（螺旋）：官方简中译名取自 oracle 补充词表
#   /Lotus/Language/Duviri/{Sad,Scared,Happy,Angry,Jealous}MoodTitleShort
# 顺序与 DE 的 5 值循环一致（悲伤→恐惧→喜悦→愤怒→嫉妒），每相 2 小时。
DUVIRI_STATES = ["Sorrow", "Fear", "Joy", "Anger", "Envy"]

DUVIRI_STATES_CN = {
    "Sorrow": "悲伤",
    "Fear": "恐惧",
    "Joy": "喜悦",
    "Anger": "愤怒",
    "Envy": "嫉妒",
}


def duviri_mood_cn(mood: str) -> str:
    """Sorrow -> 悲伤（未知值原样返回）。"""
    if i18n.is_en():
        return mood
    return DUVIRI_STATES_CN.get(mood, mood)


def duviri_cycle(now_ms: int) -> dict:
    """双衍王境螺旋（情绪）周期。

    与 browse.wf 的算法一致：``idx = floor(now_ms / 2h) % 5``（无需额外锚点偏移）。
    旧实现用 ``(now_s - 52) % 36000 // 7200``，在每小时的头 52 秒内会错相，
    且状态名直接输出英文（Fear 等），与游戏内「恐惧」不一致。

    Returns:
        ``{"state", "spiral", "stateCn", "choices", "expiry", "timeLeft"}``；
        ``choices`` 为当前及后续共 3 相（与 warframestat 的 duviriCycle.choices 对齐）。
    """
    period = 7200 * 1000  # 2 小时
    idx = (now_ms // period) % len(DUVIRI_STATES)
    left = period - (now_ms % period)
    state = DUVIRI_STATES[idx]
    choices = [DUVIRI_STATES[(idx + i) % 5] for i in range(3)]
    # spiral 字段只存英文状态名，中文名由 stateCn 提供；
    # 后缀由 fmt_cetus 统一加，避免「Sorrow Spiral 螺旋」重复拼。
    return {
        "state": state,
        "spiral": state,
        "stateCn": duviri_mood_cn(state),
        "choices": choices,
        "choicesCn": [duviri_mood_cn(c) for c in choices],
        "expiry": _iso(now_ms + left),
        "timeLeft": _fmt_left(left),
        "leftMs": left,
    }


# 扎里曼号派系轮换（Grineer / Corpus）。
#   · 节拍 = 赏金周期 150 分钟 —— 实测 `ZarimanSyndicate.Expiry` 与
#     `CetusSyndicate.Expiry` **逐毫秒相同**（如 2026-09-12 06:19:44.656Z），
#     browse.wf 也是拿同一个 `bounty-cycle.expiry` 画它的倒计时。
#   · 派系没有独立字段，而是由 **`Seed` 的最低位**决定。这是 browse.wf oracle
#     的做法（`wf.browse.oracle/bounty-cycle.pluto`，取自游戏脚本
#     `SyndicateMissionGenerator.lua` 的 CheckFaction 判据）：
#         zarimanFaction = {"FC_GRINEER","FC_CORPUS"}[(Seed & 1) + 1]
#     实测校验：当前周期 Seed=34370（偶）-> oracle 报 FC_GRINEER ✔
#              2026-09-09 抓包 Seed=59621（奇）-> FC_CORPUS ✔
#   · ⚠️ 不要拿 CetusSyndicate 的 Seed 来算：同一周期内它可能与 Zariman 的**不同**
#     （实测 59620 vs 59621），用错会把派系整体反掉。
#   · ⚠️ 也不要改成「周期序号奇偶」的推算 —— Seed 由 DE 每周期直接下发，
#     自校准、永不漂移；推算版本一旦遇到维护/版本更新重置周期链就会错。
_ZARIMAN_STATES = ("grineer", "corpus")


def zariman_cycle(seed: Optional[int], expiry_ms: Optional[int], now_ms: int) -> dict:
    """扎里曼号：Grineer / Corpus 派系轮换（周期同赏金，150 分钟一换）。

    Args:
        seed: ``ZarimanSyndicate.Seed``，最低位 0 = Grineer / 1 = Corpus。
        expiry_ms: 该周期的结束时间戳（毫秒）。
        now_ms: 当前时间戳（毫秒）。
    """
    if not expiry_ms:
        return {}
    left = max(0, expiry_ms - now_ms)
    if seed is None:
        # ★ 2026-10-11：没有 Seed 就判不出派系 —— 返回「未知」，不再默认成 grineer
        #   （旧写法 ``int(seed or 0)`` 把缺字段当偶数，卡面上是一条编出来的派系）。
        return {
            "state": "unknown",
            "stateCn": "未知",
            "expiry": _iso(expiry_ms),
            "timeLeft": _fmt_left(left),
        }
    state = _ZARIMAN_STATES[(int(seed) & 1)]
    return {
        "state": state,
        "stateCn": "Grineer" if state == "grineer" else "Corpus",
        "expiry": _iso(expiry_ms),
        "timeLeft": _fmt_left(left),
    }
