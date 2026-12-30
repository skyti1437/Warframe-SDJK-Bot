"""中英文基础文案。每个功能只维护自己的键，跨组重名在加载时拒绝。"""

from __future__ import annotations

from . import (
    shared,
    world,
    missions,
    subscriptions,
    rotation,
    relics,
    market,
    riven_build,
    riven_analysis,
    riven,
    scan,
    loadout_cards,
    loadout,
    backend,
)


def _merge(groups) -> dict[str, tuple[str, str]]:
    result = {}
    for build in groups:
        entries = build()
        duplicates = result.keys() & entries.keys()
        if duplicates:
            raise ValueError(f"{build.__module__}: duplicate message IDs {sorted(duplicates)!r}")
        result.update(entries)
    return result


def catalog() -> dict[str, tuple[str, str]]:
    # 逐个读取，不在模块中长期持有第二份大字典。
    return _merge(
        (
            shared.messages,
            world.messages,
            missions.messages,
            subscriptions.messages,
            rotation.messages,
            relics.messages,
            market.messages,
            riven_build.messages,
            riven_analysis.messages,
            riven.messages,
            scan.messages,
            loadout_cards.messages,
            loadout.messages,
            backend.messages,
        )
    )
