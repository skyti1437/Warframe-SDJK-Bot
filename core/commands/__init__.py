"""Public command handlers, loaded on demand so card models can import Reply independently."""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING

from .base import Reply as Reply

if TYPE_CHECKING:
    from .dun import DunCommands as DunCommands
    from .daily import DailyCommands as DailyCommands
    from .progress import ProgressCommands as ProgressCommands
    from .arbitration import ArbitrationCommands as ArbitrationCommands
    from .market import MarketCommands as MarketCommands
    from .relic import RelicCommands as RelicCommands
    from .riven import RivenCommands as RivenCommands
    from .scan import ScanCommands as ScanCommands
    from .vision import VisionCommands as VisionCommands
    from .wiki_misc import WikiMiscCommands as WikiMiscCommands
    from .rotations import RotationCommands as RotationCommands
    from .player import PlayerCommands as PlayerCommands

_HANDLERS = {
    "DunCommands": ".dun",
    "DailyCommands": ".daily",
    "ProgressCommands": ".progress",
    "ArbitrationCommands": ".arbitration",
    "MarketCommands": ".market",
    "RelicCommands": ".relic",
    "RivenCommands": ".riven",
    "ScanCommands": ".scan",
    "VisionCommands": ".vision",
    "WikiMiscCommands": ".wiki_misc",
    "RotationCommands": ".rotations",
    "PlayerCommands": ".player",
}

__all__ = ["Reply", *_HANDLERS]


def __getattr__(name):
    module = _HANDLERS.get(name)
    if module is None:
        raise AttributeError(name)
    return getattr(import_module(module, __name__), name)


def __dir__():
    return sorted(set(globals()) | set(__all__))
