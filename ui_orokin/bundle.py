"""Classic views share the standard fissure and comparison actions."""

from .render import ImageRenderer

if "." in __package__:
    from ..host.views import BaseViews
    from ..host.skins import SkinPanel
else:
    from host.views import BaseViews
    from host.skins import SkinPanel


class Bundle(BaseViews):
    panel = SkinPanel
    renderer = ImageRenderer
