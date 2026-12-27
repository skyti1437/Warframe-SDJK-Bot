"""Only store whitelisted material counts, tracked set IDs and mastery stages."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path

from .collection_catalog import MAX_STOCK, STATES
from .player_storage import player_transaction
from .store import finish_write


@dataclass(frozen=True, slots=True)
class Edit:
    field: str
    key: str
    value: int
    expected: int | None = None

    def validate(self, index):
        if type(self.key) is not str:
            raise ValueError("Bad ID")
        gear = index.gear.get(self.key)
        if self.field == "stock" and self.key in index.by_part:
            maximum = MAX_STOCK
        elif self.field == "track" and gear and gear.parts:
            maximum = 1
        elif self.field == "stage" and gear and gear.masterable:
            maximum = len(STATES) - 1
        else:
            raise ValueError("Unavailable entry")
        values = [self.value] if self.expected is None else [self.value, self.expected]
        if not all(type(n) is int and 0 <= n <= maximum for n in values):
            raise ValueError("Invalid value")


@dataclass(frozen=True, slots=True)
class Inventory:
    stock: dict = field(default_factory=dict)
    track: dict = field(default_factory=dict)
    stage: dict = field(default_factory=dict)
    conflict: bool = False


class Shelf:
    def __init__(self, path: Path):
        self.path = path

    async def access(self, owner, index, edit=None):
        if edit:
            edit.validate(index)
        return await finish_write(asyncio.to_thread(self._transaction, owner, edit))

    def _transaction(self, owner, edit):
        with player_transaction(self.path, owner) as (db, token):
            db.execute(
                "CREATE TABLE IF NOT EXISTS collection("
                "owner BLOB NOT NULL,field TEXT NOT NULL, item TEXT NOT NULL,value INTEGER NOT NULL,"
                "PRIMARY KEY(owner,field,item)) WITHOUT ROWID"
            )
            rows = {"stock": {}, "track": {}, "stage": {}}
            for kind, item, n in db.execute(
                "SELECT field,item,value FROM collection WHERE owner=?", (token,)
            ):
                if kind in rows:
                    rows[kind][item] = n
            if edit:
                cells = rows[edit.field]
                before = cells.get(edit.key, 0)
                # Two different cards can be open in different private chats.
                # Never let an old value overwrite a more recent manual edit.
                if edit.expected is not None and edit.expected != before and edit.value != before:
                    return Inventory(**rows, conflict=True)
                args = (token, edit.field, edit.key)
                if edit.value:
                    db.execute(
                        "INSERT OR REPLACE INTO collection VALUES(?,?,?,?)", (*args, edit.value)
                    )
                    cells[edit.key] = edit.value
                else:
                    db.execute("DELETE FROM collection WHERE owner=? AND field=? AND item=?", args)
                    cells.pop(edit.key, None)
            return Inventory(**rows)
