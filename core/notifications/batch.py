"""一次事件检查产生的待提交结果。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from ..store import Subscription


@dataclass(slots=True)
class EventBatch:
    """同一组事件的基线和投递信息先在此暂存，检查完整成功后才能被守护任务使用。"""

    platform: str
    subscriptions: list[Subscription]
    wanted: set[str]
    baseline: dict
    events: list[tuple[str, str, str]] = field(default_factory=list)
    matches: dict[str, set[str]] = field(default_factory=dict)
    texts: dict[str, Callable[[set[str]], str]] = field(default_factory=dict)
    metadata: dict[tuple[str, str], dict] = field(default_factory=dict)
