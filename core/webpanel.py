"""Compatibility alias for older imports. All implementation lives in the host."""

import sys

if "." in __package__:
    from ..host import webpanel as _adapter
else:
    from host import webpanel as _adapter

sys.modules[__name__] = _adapter
