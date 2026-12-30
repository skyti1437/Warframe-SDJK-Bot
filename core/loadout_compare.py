"""Compatibility alias for older imports. All implementation lives in the host."""

import sys

if "." in __package__:
    from ..host import loadout_compare as _adapter
else:
    from host import loadout_compare as _adapter

sys.modules[__name__] = _adapter
