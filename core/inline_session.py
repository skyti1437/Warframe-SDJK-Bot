# -*- coding: utf-8 -*-
"""玩家交互视图的共享会话绑定（不向前端暴露原始会话或玩家标识）。"""

from __future__ import annotations

import hashlib
import json

from .store import group_scope


def supports_view(event) -> bool:
    return getattr(
        getattr(event, "platform_meta", None), "support_ui_interaction", False
    ) is True and all(
        callable(getattr(event, name, None))
        for name in (
            "view_result",
            "get_ui_interaction",
            "get_platform_id",
            "get_session_id",
            "get_sender_id",
        )
    )


def is_webchat(event) -> bool:
    if not supports_view(event):
        return False
    name = getattr(event, "get_platform_name", None)
    return (name() if callable(name) else event.get_platform_id()) == "webchat"


def session_binding(event, groups, token, *, error=ValueError) -> str:
    """用每张卡独立 token 派生 SHA-256 绑定摘要，防止跨会话回放。"""
    platform = event.get_platform_id()
    session = event.get_session_id()
    extra = getattr(event, "get_extra", None)
    ids = (
        platform,
        session,
        event.get_sender_id(),
        extra("view_history_platform_id", platform) if extra else platform,
        extra("view_session_id", session) if extra else session,
        event.unified_msg_origin,
        group_scope(event, groups),
        group_scope(event),
    )
    if not all(isinstance(value, str) and value.strip() for value in ids):
        raise error("无法确认当前会话或玩家，请重新查询。")
    return hashlib.sha256(json.dumps([token, *ids], ensure_ascii=False).encode()).hexdigest()
