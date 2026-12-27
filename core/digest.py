"""Build and claim one daily issue. Rendering and platform delivery stay in the host."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
CATCH_UP_SECONDS = 2 * 3600


def _active(state: dict) -> bool:
    return bool(state.get("push") and not state.get("push_pause"))


@dataclass(frozen=True, repr=False)
class DailyIssue:
    """A snapshot of the schedule before rendering. Only this schedule may be claimed."""

    scope: str
    day: str
    schedule: dict

    @property
    def target(self) -> str:
        return self.schedule.get("origin") or self.scope

    def permitted(self, can_push: Callable[[str], bool]) -> bool:
        # Isolated group sessions may have a different session suffix. They must
        # belong to the same adapter instance and the same message type.
        if not isinstance(self.target, str):
            return False
        scope = self.scope.split(":", 2)
        target = self.target.split(":", 2)
        return (
            len(scope) == len(target) == 3
            and all(scope)
            and bool(target[2])
            and scope[:2] == target[:2]
            and can_push(self.scope)
            and can_push(self.target)
        )

    @classmethod
    def due(cls, scope: str, state: dict, local: datetime, can_push: Callable[[str], bool]):
        schedule = state.get("digest")
        if not _active(state) or not isinstance(schedule, dict):
            return None
        clock = schedule.get("time")
        day = local.date().isoformat()
        if not isinstance(clock, str) or not CLOCK.fullmatch(clock) or schedule.get("last") == day:
            return None
        hours, minutes = map(int, clock.split(":"))
        scheduled = local.replace(hour=hours, minute=minutes, second=0, microsecond=0)
        if not 0 <= local.timestamp() - scheduled.timestamp() < CATCH_UP_SECONDS:
            return None
        issue = cls(scope, day, dict(schedule))
        return issue if issue.permitted(can_push) else None

    async def claim(self, groups, can_push: Callable[[str], bool]) -> bool:
        # The store serializes edits and publishes only after its atomic write.
        # Recheck after both awaits (render and write) before touching an adapter.
        claimed = False
        marked = {**self.schedule, "last": self.day}

        def mark(current):
            nonlocal claimed
            if (
                current != self.schedule
                or not _active(groups.get(self.scope))
                or not self.permitted(can_push)
            ):
                return current
            claimed = True
            return marked

        await groups.edit_option(self.scope, "digest", mark)
        if not claimed:
            return False
        state = groups.get(self.scope)
        if state.get("digest") == marked and _active(state) and self.permitted(can_push):
            return True
        await self.undo(groups)
        return False

    async def undo(self, groups) -> None:
        """Undo only a known non-delivery. Never overwrite intervening settings."""
        marked = {**self.schedule, "last": self.day}
        await groups.edit_option(
            self.scope, "digest", lambda current: self.schedule if current == marked else current
        )
