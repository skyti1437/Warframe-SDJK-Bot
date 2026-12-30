# -*- coding: utf-8 -*-
"""Warframe SDJKBOT（AstrBot 插件）核心业务层。"""

from .parser import parse, parse_wm, parse_wr, parse_fissure_filter  # noqa: F401

__version__ = "1.5.0"


def __getattr__(name):
    # Offline data readers can operate on a copy of core/ without loading an installation.
    if name in ("__brand__", "__brand_card__"):
        from .profile import PROFILE

        return PROFILE.brand if name == "__brand__" else PROFILE.card_brand
    raise AttributeError(name)
