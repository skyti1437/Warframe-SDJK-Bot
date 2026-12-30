"""配卡工作台。首次发送使用 compare_view_result，动作回调只接收平台认证的事件。"""

from __future__ import annotations


import asyncio
import hashlib
import json


if "." in __package__:
    from ..core.profile import PROFILE
    from ..core import damage_engine as de
    from ..core.request_queue import QueueUnavailable
    from ..core.loadout_session import (  # noqa: F401
        _scope,
        LoadoutCompareReply,
        _supports_view,
        fixed_lines_for_view,
        _catalog,
        _slots,
        _pending,
        _weapon_panel,
        _values,
        _warnings,
        attach_compare_view,
        _check_engine,
        _difference,
        _compare,
        compare_pair,
        _Actions,
        _actions,
        _check_command,
    )
else:
    from core.profile import PROFILE
    from core import damage_engine as de
    from core.request_queue import QueueUnavailable
    from core.loadout_session import (  # noqa: F401
        _scope,
        LoadoutCompareReply,
        _supports_view,
        fixed_lines_for_view,
        _catalog,
        _slots,
        _pending,
        _weapon_panel,
        _values,
        _warnings,
        attach_compare_view,
        _check_engine,
        _difference,
        _compare,
        compare_pair,
        _Actions,
        _actions,
        _check_command,
    )

CALCULATE = PROFILE.action_id("loadout_compare")
EXPLAIN = PROFILE.action_id("loadout_explain")
CANCEL = PROFILE.action_id("loadout_cancel")
VIEW_SPEC = {
    "name": "loadout-compare",
    "title": "配卡对比",
    "target": "chat_workbench",
    "version": 1,
    "actions": [CALCULATE, EXPLAIN, CANCEL],
}


def compare_view_result(event, reply):
    """发送层传入最终的 Reply。返回可 yield 的视图，普通卡返回 None。"""
    if not isinstance(reply, LoadoutCompareReply) or not _supports_view(event):
        return None
    data = reply.loadout_compare
    if data["scope"] != _scope(event, data["token"]):
        return None
    if "." in __package__:
        from ..core.card_text import text_card
    else:
        from core.card_text import text_card

    try:
        return event.view_result(
            name=VIEW_SPEC["name"],
            title=VIEW_SPEC["title"],
            data=data,
            text=text_card(reply.title, reply.lines, reply.footer),
        )
    except (ValueError, TypeError):
        return None


# 仅限制可选的模型解释，复算结果和引擎调用的超时策略保持独立。
CONVERSATION_TIMEOUT = 5
SUBMIT_TIMEOUT = 15
EXPLANATION_TIMEOUT = 180
CANCEL_TIMEOUT = 5
TIMEOUT_NOTICE = "上次解释超时，已请求取消。数值对比仍可查看。"


async def _stop(actions, run):
    """点击取消、超时与插件卸载可同时发生。每个实际回合只发一份取消请求。"""

    async def cancel():
        try:
            await asyncio.wait_for(run.cancel(), CANCEL_TIMEOUT)
            return True
        except Exception:
            return False
        finally:
            actions.stopping.pop(id(run), None)

    if id(run) not in actions.stopping:
        actions.stopping[id(run)] = asyncio.create_task(cancel())
    return await asyncio.shield(actions.stopping[id(run)])


async def _watch(actions, key, run, ticket):
    # AgentRun.result 会屏蔽调用方的取消。超时后必须显式请求停止实际回合。
    pending = asyncio.create_task(run.result())
    try:
        if not (await asyncio.wait({pending}, timeout=EXPLANATION_TIMEOUT))[0]:
            actions.timed_out.append(ticket)
            if not await _stop(actions, run) and not actions.closed:
                # 宿主未确认时，让用户仍能手动重试取消。监听也有截止时间。
                await asyncio.wait({pending}, timeout=EXPLANATION_TIMEOUT)
    except Exception:
        pass  # 宿主管理模型输出，工作台保留数值。
    finally:
        if key in actions.runs and actions.runs[key][0] is run:
            actions.runs.pop(key)
        if not pending.done():
            pending.cancel()
        await asyncio.gather(pending, return_exceptions=True)


async def _explain(host, event, data, actions, key):
    pair = data["comparison"]
    if not pair:
        return "请先复算 A、B。"
    ticket = (key, pair["id"])
    if ticket in actions.timed_out:
        return TIMEOUT_NOTICE
    if data["explained"] or ticket in actions.submitted or key in actions.runs:
        return "解释已提交，可在当前会话查看。"
    try:
        from astrbot.api.agents import PlainInput

        origin = event.unified_msg_origin
        cid = await asyncio.wait_for(
            host.context.conversation_manager.get_curr_conversation_id(origin),
            CONVERSATION_TIMEOUT,
        )
        if data["conversation"] and (
            not cid or hashlib.sha256(cid.encode()).hexdigest() != data["conversation"]
        ):
            return "对话已切换，请在当前对话重新打开配装。"
        if not cid or actions.closed:
            return "当前会话无法提交解释，仍可查看对比。"
        _check_command(host, event, data["command"])
        # 输入仅取服务端已确认的槽位和数值。缺项、原图、OCR 原文及玩家输入不进入 turn。
        summary = {
            "metrics": pair["metrics"],
            "slots": pair["slots"],
            "windowSeconds": data["request"]["windowSeconds"],
        }
        instruction = {
            "en": "Explain in English how B differs from A under the same conditions. "
            "Relative changes are ratios. A null ratio means a zero baseline. "
            "Use only differences supported by the figures.",
            "tc": "請用繁體中文解釋在相同條件下，B 相對於 A 的變化。relative 為相對變化比例，空值代表基準為零。只解釋有數值依據的差異。",
        }.get(
            data.get("lang"),
            "请根据同一工况的复算解释 B 相对 A 的变化。relative 为相对变化比例，空值表示基线为零。只解释有数值依据的差异。",
        )
        prompt = instruction + "\n" + json.dumps(summary, ensure_ascii=False, allow_nan=False)
        run = await asyncio.wait_for(
            host.context.agent.run_turn(
                umo=origin, conversation_id=cid, input_message=[PlainInput(text=prompt)]
            ),
            SUBMIT_TIMEOUT,
        )
        if actions.closed:
            await _stop(actions, run)
            return "工作台已关闭。"
        actions.submitted.append(ticket)
        actions.runs[key] = run, asyncio.create_task(_watch(actions, key, run, ticket))
        data["explained"] = True
        return "解释已提交，结果将发到当前会话。"
    except asyncio.TimeoutError:
        return "提交解释超时，可重试。数值对比已保留。"
    except Exception:
        return "当前无法提交模型解释，可继续查看数值对比。"


async def handle_compare_action(host, event, *, editor=None):
    """在 ui_action 处理器中 yield await handle_compare_action(self, event)。"""
    view_spec = editor.VIEW_SPEC if editor else VIEW_SPEC
    calculate, explain, cancel = view_spec["actions"]
    action = event.get_ui_interaction()
    view = getattr(action, "view", None)
    scope = _scope(event, view.data.get("token")) if view else None
    if (
        not scope
        or getattr(action, "source", None) != "view"
        or not getattr(view, "id", None)
        or view.name != view_spec["name"]
        or view.version != view_spec["version"]
        or action.action_id not in view_spec["actions"]
        or not action.interaction_id
        or view.data.get("scope") != scope
        or view.data.get("instance", view.id) != view.id
    ):
        raise ValueError("工作台与当前会话或操作者不匹配。")
    if editor:
        editor.authorize(host, event, view.data)
    payload = action.data
    fields = (
        {"revision", "draft" if editor else "slots"}
        if action.action_id == calculate
        else {"revision"}
    )
    if type(payload) is not dict or payload.keys() != fields:
        raise ValueError("无效的工作台动作参数。")
    revision = payload["revision"]
    if type(revision) is not int or revision != view.revision or revision != view.data["revision"]:
        raise ValueError("工作台已更新，请刷新后再操作。")
    state = {**view.data, "instance": view.id, "revision": revision + 1, "error": ""}
    key = (scope, view.id)
    actions = _actions(host)
    if key in actions.busy or actions.closed:
        raise ValueError("工作台繁忙或已关闭，请稍后重试。")
    actions.busy.add(key)
    try:
        if action.action_id != cancel:
            _check_command(host, event, state["command"])
        if action.action_id == calculate:
            state.update(comparison=None, explained=False)
            try:
                if not editor:
                    state["b"] = _slots(payload["slots"], state["catalog"])
                if not de.engine_ready(host.cfg, host.damage_engine):
                    raise ValueError("伤害引擎未就绪。")
                port = de.portable_endpoint(host.cfg, host.damage_engine)
                result = (
                    await editor.compare(host, port, event, state, payload["draft"])
                    if editor
                    else await _compare(host, port, event, state, state["b"])
                )
                state.update(result)
                status = "已按相同工况复算。"
            except de.EngineVersionMismatch:
                status = "引擎身份已变化或无法确认，请重新发送伤害指令并复算。"
            except (ValueError, QueueUnavailable) as exc:
                status = "未完成两侧复算，请重新计算。"
                state["error"] = editor.safe_error(exc) if editor else str(exc)
            except (TypeError, KeyError, AttributeError, IndexError, ArithmeticError):
                status = "引擎回执损坏，请重新计算。"
        elif action.action_id == explain:
            status = await _explain(host, event, state, actions, key)
        elif key in actions.runs:
            run, watcher = actions.runs[key]
            if await _stop(actions, run):
                watcher.cancel()
                await asyncio.gather(watcher, return_exceptions=True)
                actions.runs.pop(key, None)
                status = "已取消解释。"
            else:
                status = "取消未获确认，请重试。"
        elif (key, (state.get("comparison") or {}).get("id")) in actions.timed_out:
            status = TIMEOUT_NOTICE
        else:
            status = "当前没有运行中的解释。"
        state.update(status=status, cancellable=key in actions.runs)
        return event.view_result(data=state)
    finally:
        actions.busy.discard(key)


async def close_compare(host):
    """插件停止时取消实际模型回合，等待本地结果监听退出。"""
    actions = _actions(host)
    actions.closed = True
    runs = list(actions.runs.values())
    await asyncio.gather(*(_stop(actions, run) for run, _ in runs), return_exceptions=True)
    for _, watcher in runs:
        watcher.cancel()
    await asyncio.gather(*(watcher for _, watcher in runs), return_exceptions=True)
    actions.runs.clear()
