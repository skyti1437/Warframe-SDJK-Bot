"""Small, transport-independent receipts for accepted sources. No host names or IDs."""

from __future__ import annotations
from dataclasses import dataclass
import math
import time

from . import de_worldstate

WORLD_TTL = 600
WORLD_FUTURE = 120
ORIGINS = {
    "tenet": "wiki",
    "coda": "wiki",
    "acrithis": "wiki",
    "natahgasa": "wiki",
    "riven_weekly": "de",
    "riven_rt": "market",
    "wm_ranks": "market",
    "baro": "community",
    "arbitration": "community",
    "drops": "de",
}
WEEKLY = {"acrithis", "natahgasa"}
ROTATIONS = {"tenet", "coda"}


def indicator(key, data, parts):
    """Limit public metadata to stable IDs independent of free-form upstream notes."""
    origin = ORIGINS.get(key, "unknown")
    route = "unknown"
    if key in WEEKLY | ROTATIONS:
        field = "valence_source" if key in ROTATIONS else "source"
        note = data.get(field)
        note = note[:120].casefold() if isinstance(note, str) else ""
        if key in WEEKLY and data.get("channel") in ("wiki", "bot-data"):
            route = data["channel"]
        elif note.startswith("wfhelper"):
            route = "wfhelper"
        elif note.startswith(("community", "社区快照")):
            route = "bot-data"
        elif note.startswith("wiki"):
            route = "wiki"
        elif not note and not data.get("items" if key in WEEKLY else "valence_snapshot"):
            route = "pending"
    elif key in {"baro", "arbitration"}:
        statuses = {kind for kind, _text, _params in parts}
        route = (
            "seed" if "seed" in statuses else "bot-data" if "snapshot" in statuses else "unknown"
        )
    elif key == "drops":
        route = "seed"
    elif key in {"riven_rt", "wm_ranks", "riven_weekly"}:
        route = "direct" if data.get("fetched" if key == "riven_weekly" else "ts") else "pending"
    return {"key": key, "origin": origin, "via": route}


@dataclass(frozen=True, slots=True)
class WorldReceipt:
    """Latest complete-bundle read only. No payload, error strings, URLs or user data."""

    channel: str
    asof: int | None
    fallback: bool
    reused: bool
    errors: int

    @classmethod
    def read(cls, bundle, channel, *, fallback=False, reused=False):
        if not isinstance(bundle, dict) or channel not in ("de", "de-configured", "community"):
            return None
        try:
            ms = de_worldstate._ms(bundle.get("timestamp"))
        except (ValueError, TypeError, OSError, OverflowError):
            ms = None
        stamp = ms // 1000 if ms and 0 < ms < 4102444800000 else None
        failures = bundle.get("_failed")
        failed = len(failures) if isinstance(failures, (list, dict, set, tuple, frozenset)) else 0
        return cls(channel, stamp, bool(fallback), bool(reused), failed)

    def summary(self, now):
        age = now - self.asof if self.asof else None
        valid = age is not None and -WORLD_FUTURE <= age < WORLD_TTL
        return {
            "key": "world",
            "via": self.channel,
            "origin": "community" if self.channel == "community" else "de",
            "asof": self.asof,
            "status": "unknown"
            if age is None
            else "stale"
            if not valid
            else "partial"
            if self.errors
            else "ok",
            "fallback": self.fallback,
            "reused": self.reused,
            "sections_failed": self.errors,
        }


def summary(client, now=None):
    """Never refresh data for overview. Report age even while a source is cooling down."""
    if now is None or not math.isfinite(now):
        now = time.time()
    previous = getattr(client, "_world_receipt", None)
    row = (
        previous.summary(now)
        if isinstance(previous, WorldReceipt)
        else {"key": "world", "origin": "unknown", "via": "pending", "status": "unknown"}
    )
    return {
        "last": row,
        "preferred": "de" if getattr(client, "worldsource", "de") == "de" else "community",
        # The direct source is always available to the source-refresh operation.
        # The optional proxy is a transport for that same page.
        "wiki": True,
        "wiki_proxy": getattr(client, "flare_enabled", False) is True,
        "wfhelper": getattr(client, "wfhelper_valence", False) is True,
    }
