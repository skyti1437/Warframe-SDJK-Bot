# -*- coding: utf-8 -*-
"""紫卡多形态词条（主要/次要/大气/近战等）的繁体中文展示与反查。"""

from __future__ import annotations

from collections import defaultdict
from types import MappingProxyType

from . import matching, paths

_MODE_TC = {
    "Primary": "主要",
    "Secondary": "次要",
    "Atmosphere": "大氣",
    "Melee": "近戰",
    "Dual Swords": "雙劍",
    "Heavy Blade": "巨刃",
}


@paths.table_index("de/riven_families.json")
def _index(table):
    names = matching.riven_tc_names()
    labels = {}
    by_label = defaultdict(list)
    for english in paths.table_section(table, "by_name"):
        base, sep, mode = english.rpartition(" (")
        if not sep or not mode.endswith(")") or not (suffix := _MODE_TC.get(mode[:-1])):
            continue
        title = names.get(english)
        if not title and (local := names.get(base)):
            title = f"{local}（{suffix}）"
        if title:
            labels[english] = title
            by_label[matching.normalize(title)].append(english)
    return MappingProxyType(labels), {key: tuple(sorted(ids)) for key, ids in by_label.items()}


def labels_tc():
    return _index()[0]


def mode_label_tc(name, label=None):
    if isinstance(label, (list, tuple)) and len(label) == 2:
        full = label[1]
        if isinstance(full, str) and full.startswith(name + " ("):
            name = full
    return labels_tc().get(name, "") if " (" in name else ""


def names_for_query(query):
    ids = matching.riven_tc_ids(query)
    if ids or not query.rstrip().endswith((")", "）")):
        return ids
    return _index()[1].get(matching.normalize(query), ())
