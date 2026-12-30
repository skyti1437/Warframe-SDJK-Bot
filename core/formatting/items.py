"""物品名称与别名。"""

from __future__ import annotations

from .. import drops, i18n
from ..game_terms import term
from ..ui_messages import ui

from .common import _HAS_CJK


# ---------------------------------------------------------------------------
# 市场排行 / 趋势
# ---------------------------------------------------------------------------


def official_item_display(english: str, legacy: str = "", *, official_en="") -> str:
    """消费已登记的旧奖励名，或定位唯一的官方资产身份。"""
    from ..game_terms import tc_name_matches

    if legacy and (name := drops.relic_reward_term(drops.legacy_reward_id(legacy))):
        return name
    matches = tc_name_matches(english)
    identities = {row[0] for row in matches if row[2].casefold() == english.casefold()}
    if len(identities) == 1:
        return term(next(iter(identities)), "name", official_en=official_en).display()
    if len(identities) > 1:
        resolved = {
            res.text
            for ident in identities
            if (res := term(ident, "name")).resolved_locale and res.text
        }
        if len(resolved) == 1:
            return next(iter(resolved))
    return official_en or ui("term.missing")


def _item_name(r: dict) -> str:
    """排行行的物品名：中文模式 zh 优先，英文模式 en 优先。"""
    if i18n.uses_tc_pack():
        english = r.get("en") or r.get("official_en") or ""
        ref = r.get("game_ref") or r.get("gameRef")
        if not ref and "mod" in (r.get("tags") or ()):
            from ..damage_calc import find_mod_exact

            mod = find_mod_exact(r.get("en") or r.get("zh") or "") or {}
            ref = mod.get("_source_unique_name")
        if ref:
            result = term(ref, "name", official_en=english)
            if result.resolved_locale:
                return result.text
        label = r.get("name") or ""
        legacy = r.get("zh") or label
        if not english and label and not _HAS_CJK.search(label):
            english = label
        return official_item_display(english, legacy, official_en=english)
    if i18n.is_en():
        return r.get("en") or r.get("zh") or r.get("slug") or "?"
    return r.get("zh") or r.get("en") or r["slug"]
