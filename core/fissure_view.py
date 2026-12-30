"""Compatibility alias for older imports. All implementation lives in the host."""

import sys

if "." in __package__:
    from ..host import fissure_view as _adapter
else:
    from host import fissure_view as _adapter

sys.modules[__name__] = _adapter
