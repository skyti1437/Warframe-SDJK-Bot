"""One local transaction per manual edit. Only a keyed owner digest enters SQLite."""

import hashlib
import hmac
import secrets
import sqlite3
from contextlib import closing, contextmanager


def validate_edit(parsed):
    """A negative quantity can look like a page selector, including page one."""
    if (
        parsed.unknown_modifiers
        or parsed.whisper
        or any(token[1:].isdigit() for token in parsed.modifiers)
    ):
        raise ValueError("Unexpected write arguments")


@contextmanager
def player_transaction(path, owner):
    if not isinstance(owner, bytes) or not owner:
        raise ValueError("Missing player")
    with closing(sqlite3.connect(path, timeout=4)) as db, db:
        db.execute("PRAGMA secure_delete=ON")
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "CREATE TABLE IF NOT EXISTS seed(id INTEGER PRIMARY KEY CHECK(id=1), salt BLOB NOT NULL)"
        )
        row = db.execute("SELECT salt FROM seed WHERE id=1").fetchone()
        if row is None:
            salt = secrets.token_bytes(32)
            db.execute("INSERT INTO seed VALUES(1,?)", (salt,))
        else:
            salt = row[0]
        yield db, hmac.new(salt, owner, hashlib.sha256).digest()
