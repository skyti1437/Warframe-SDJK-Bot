"""Deterministic service fixtures for the short session planner."""

from __future__ import annotations
import time


def bundle(at=None):
    now = int(time.time()) if at is None else at

    def window(minutes, **kw):
        return dict(activation=now - 120, expiry=now + 60 * minutes, **kw)

    return dict(
        timestamp=now - 20,
        sortie=window(340, variants=[{}, {}, {}]),
        archonHunt=window(750, bossCode="Boreal"),
        cetusCycle=window(18, state="night"),
        vallisCycle=window(14, state="cold"),
        cambionCycle=window(21, state="fass"),
        duviriCycle=window(58, state="anger"),
        zarimanCycle=window(31, state="grineer"),
        voidTrader={},
        fissures=[
            window(3, id="short", node="Too short", tier="Meso", missionType="Capture"),
            window(14, id="first", node="Hepit", tier="Lith", missionType="Capture"),
            window(38, id="second", node="Ukko", tier="Meso", missionType="Capture"),
            window(21, id="third", node="Io", tier="Neo", missionType="Defense"),
        ],
        syndicateMissions=[window(52, syndicateKey="OstronSyndicate", jobs=[{"type": "test"}])],
    )
