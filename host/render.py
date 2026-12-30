"""Resolve the renderer from the installed profile, including nested AstrBot packages."""

from importlib import import_module
import sys

if "." in __package__:
    from ..core.profile import PROFILE
else:
    from core.profile import PROFILE

# Both shells expose the same renderer import. No second module instance or font cache.
prefix = __package__.removesuffix("host")
sys.modules[__name__] = import_module(f"{prefix}{PROFILE.shell}.render")
