"""平原和双衍切换。"""

from __future__ import annotations

from .. import i18n
from ..de_worldstate import DUVIRI_STATES, DUVIRI_STATES_CN
from ..formatters import _left as _left_text, countdown
from ..ui_messages import ui

from .batch import EventBatch


def _cycle_state(data, allowed) -> str:
    # 先校验再产出事件；空/未知状态不能落进二选一文案的 else 分支误推并消费订阅。
    state = data.get("state") if isinstance(data, dict) else None
    if not isinstance(state, str) or state not in allowed:
        raise ValueError("周期状态缺失或无法识别")
    return state


async def _ev_cetus(daemon, batch: EventBatch) -> None:
    platform = batch.platform
    last = batch.baseline
    out = batch.events
    cetus = await daemon.client.cycle(platform, "cetus")
    state = _cycle_state(cetus, ("day", "night"))
    if last.get("cetus_state") and last["cetus_state"] != state:
        if state == "night":
            out.append(
                (
                    "夜灵",
                    f"night-{cetus.get('expiry', '')}",
                    ui(
                        "push.cetus_night",
                        remaining=_left_text(countdown(cetus.get("expiry", ""))),
                    ),
                )
            )
        elif state == "day":
            out.append(
                (
                    "夜灵",
                    f"day-{cetus.get('expiry', '')}",
                    ui("push.cetus_day"),
                )
            )
    daemon._set_baseline(last, "cetus_state", state)


async def _ev_vallis(daemon, batch: EventBatch) -> None:
    platform = batch.platform
    last = batch.baseline
    out = batch.events
    vallis = await daemon.client.cycle(platform, "vallis")
    st = _cycle_state(vallis, ("warm", "cold"))
    if last.get("vallis_state") and last["vallis_state"] != st:
        label = ui("push.vallis_warm" if st == "warm" else "push.vallis_cold")
        out.append(
            (
                "山谷",
                f"vallis-{st}-{vallis.get('expiry', '')}",
                ui(
                    "push.vallis_switch",
                    state=label,
                    remaining=_left_text(countdown(vallis.get("expiry", ""))),
                ),
            )
        )
    daemon._set_baseline(last, "vallis_state", st)


async def _ev_cambion(daemon, batch: EventBatch) -> None:
    platform = batch.platform
    last = batch.baseline
    out = batch.events
    cambion = await daemon.client.cycle(platform, "cambion")
    st = _cycle_state(cambion, ("fass", "vome"))
    if last.get("cambion_state") and last["cambion_state"] != st:
        label = "Fass" if st == "fass" else "Vome"
        out.append(
            (
                "魔胎",
                f"cambion-{st}-{cambion.get('expiry', '')}",
                ui(
                    "push.cambion_switch",
                    state=label,
                    remaining=_left_text(countdown(cambion.get("expiry", ""))),
                ),
            )
        )
    daemon._set_baseline(last, "cambion_state", st)


async def _ev_earth(daemon, batch: EventBatch) -> None:
    platform = batch.platform
    last = batch.baseline
    out = batch.events
    earth = await daemon.client.cycle(platform, "earth")
    st = _cycle_state(earth, ("day", "night"))
    if last.get("earth_state") and last["earth_state"] != st:
        label = ui("push.earth_day" if st == "day" else "push.earth_night")
        out.append(
            (
                "地球",
                f"earth-{st}-{earth.get('expiry', '')}",
                ui(
                    "push.earth_switch",
                    state=label,
                    remaining=_left_text(countdown(earth.get("expiry", ""))),
                ),
            )
        )
    daemon._set_baseline(last, "earth_state", st)


async def _ev_duviri(daemon, batch: EventBatch) -> None:
    platform = batch.platform
    last = batch.baseline
    out = batch.events
    duv = await daemon.client.cycle(platform, "duviri")
    # DE 适配器使用首字母大写；外部世界状态源也兼容小写状态名。
    st = _cycle_state(duv, (*DUVIRI_STATES, *(s.lower() for s in DUVIRI_STATES)))
    if last.get("duviri_state") and last["duviri_state"] != st:
        if i18n.uses_tc_pack():
            from .. import formatters as _fmt

            cn = (_fmt.cycle_state(st) or st).strip("「」")
            state_disp = f"「{cn}」（{st}）"
        elif i18n.is_en():
            state_disp = st
        else:
            state_disp = f"「{DUVIRI_STATES_CN[st.capitalize()]}」"
        out.append(
            (
                "双衍",
                f"duviri-{st}-{duv.get('expiry', '')}",
                ui(
                    "push.duviri_switch",
                    state=state_disp,
                    remaining=_left_text(countdown(duv.get("expiry", ""))),
                ),
            )
        )
    daemon._set_baseline(last, "duviri_state", st)
