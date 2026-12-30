"""灵化、信条、终幕、阿耶与日历轮换。"""

from __future__ import annotations

import json

from .. import i18n, paths
from ..formatters import calendar_season_name, parse_iso, rotation_window, utc_today
from ..ui_messages import ui
from ..formatting.merchants import rotation_item_name, valence_note
from ..rotation_snapshots import weapon_valence

from .batch import EventBatch
from .rules import event_code


async def _ev_rotations(daemon, batch: EventBatch) -> None:
    last = batch.baseline
    out = batch.events
    wanted = batch.wanted
    # ★ C4（2026-10-03）：灵化 / 信条 / 终幕 换轮点检测。窗口序号
    #   同源 formatters.rotation_window（与卡面同一套锚点算法）；
    #   跨点才推，文案给出新一批内容。
    _rot_push = (
        ("灵化武器", "incarnon", ui("push.rot_incarnon")),
        ("信条", "tenet", ui("push.rot_tenet")),
        ("终幕", "coda", ui("push.rot_coda")),
    )
    try:
        _rot_all = json.loads(paths.read_path("rotations.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - 数据缺失降级不报错
        _rot_all = {}
    for _ev, _rk, _icon in _rot_push:
        if event_code(_ev) not in wanted:
            continue
        _rd = _rot_all.get(_rk) if isinstance(_rot_all, dict) else None
        _passed, next_reset = rotation_window(_rd, 168 if _rk == "incarnon" else 96)
        if not next_reset:
            continue
        _weeks = _rd.get("weeks") or []
        _batches = _rd.get("batches") or []
        if _weeks:  # weekly_cycle（灵化）
            _pos = (int(_rd.get("anchor_week", 1)) - 1 + _passed) % len(_weeks)
            _items = _weeks[_pos]
            _label = ui("push.rot_week", week=_pos + 1, total=len(_weeks))
        elif _batches:  # batch_cycle（终幕）
            _pos = (int(_rd.get("anchor_idx", 0)) + _passed) % len(_batches)
            _items = _batches[_pos]
            _labels = _rd.get("batch_label") or []
            _label = (
                ui("push.rot_batch_named", label=_labels[_pos])
                if _pos < len(_labels)
                else ui("push.rot_batch_num", num=_pos + 1)
            )
        else:  # refresh_only（信条）
            _items = _rd.get("items") or []
            _label = ui("push.rot_current")
        if not _items:
            continue
        _key = f"rot-{_rk}-{_passed}"
        _prev = last.get(f"{_rk}_window")
        if _prev is not None and _prev != _key:

            def _rot_elem(el: str) -> str:
                if i18n.uses_tc_pack():
                    from .. import calculators as _calc

                    return _calc.tc_element_name(el) or str(el)
                return str(el).title() if i18n.is_en() else str(el)

            _names = ui("common.list_separator").join(
                rotation_item_name(it)
                + (
                    ui(
                        "push.rot_valence",
                        element=_rot_elem(it.get("element")),
                        bonus=it.get("bonus"),
                    )
                    if weapon_valence(it) is not None
                    else ui("push.rot_valence_pending")
                    if _rk in ("tenet", "coda")
                    else ""
                )
                for it in _items[:8]
            )
            _note = ""
            if _rk in ("tenet", "coda"):
                from datetime import timedelta

                _epoch = parse_iso(_rd.get("epoch"))
                if _epoch is not None:
                    _start = _epoch + timedelta(hours=int(_rd.get("period_hours", 96)) * _passed)
                    _note = "\n" + valence_note(_rd, _start)
            out.append(
                (
                    _ev,
                    _key,
                    ui(
                        "push.rot_message",
                        icon=_icon,
                        label=_label,
                        names=_names,
                        note=_note,
                    ),
                )
            )
        last[f"{_rk}_window"] = _key


# ★ C5（2026-10-03）：阿耶兑换 / 1999 日历 / 电波。
async def _ev_vault(daemon, batch: EventBatch) -> None:
    platform = batch.platform
    last = batch.baseline
    out = batch.events
    _pv = await daemon.client.prime_vault(platform)
    if not (_pv or {}).get("expiry"):
        raise ValueError("阿耶兑换货单缺少到期时间")
    if isinstance(_pv, dict) and _pv.get("expiry"):
        _pk = f"pv-{_pv.get('expiry')}"
        if last.get("pv_key") is not None and last["pv_key"] != _pk:
            _names = ui("common.list_separator").join(
                (it.get("name") or "") for it in (_pv.get("items") or [])[:6]
            )
            out.append(
                (
                    "阿耶兑换",
                    _pk,
                    ui("push.vault_rotated", names=_names),
                )
            )
        last["pv_key"] = _pk


async def _ev_calendar(daemon, batch: EventBatch) -> None:
    platform = batch.platform
    last = batch.baseline
    out = batch.events
    _cal = await daemon.client.calendar(platform, raise_on_error=True)
    if not (_cal or {}).get("days"):
        raise ValueError("1999 日历缺少日程")
    if isinstance(_cal, dict) and _cal.get("days"):
        _sk = f"cal-season-{_cal.get('season')}-{_cal.get('yearIteration')}"
        if last.get("cal_season") is not None and last["cal_season"] != _sk:
            season = calendar_season_name(str(_cal.get("season") or ""))
            out.append(
                (
                    "1999日历",
                    _sk,
                    ui(
                        "push.calendar_season",
                        season=season,
                        year=_cal.get("yearIteration"),
                    ),
                )
            )
        # 兼容曾下发公历日期的自定义源。游戏内日程用 1999 日期，玩家按顺序完成。
        _today = utc_today()
        _day = next((d for d in _cal["days"] if d.get("date") == _today), None)
        if _day:
            # 键含**日程签名**：同日日程被 DE 更新也推（日切自然推）
            _sig_d = ",".join(sorted(e.get("name") or "" for e in (_day.get("events") or [])))[:40]
            _dk = f"cal-{_today}-{_sig_d}"
            if last.get("cal_day") is not None and last["cal_day"] != _dk:
                _evs = [e.get("name") for e in (_day.get("events") or []) if e.get("name")]
                out.append(
                    (
                        "1999日历",
                        _dk,
                        ui(
                            "push.calendar_day",
                            day=_today,
                            items=ui("common.list_separator").join(_evs[:6])
                            or ui("push.calendar_no_entries"),
                        ),
                    )
                )
            last["cal_day"] = _dk
        last["cal_season"] = _sk
