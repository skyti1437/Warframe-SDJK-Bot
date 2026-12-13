# -*- coding: utf-8 -*-
"""由稳定游戏身份查官方词条。"""

from __future__ import annotations

import re
import threading
from collections import OrderedDict
from dataclasses import dataclass
from types import MappingProxyType

from . import i18n, matching

_FIELDS = {
    "asset": frozenset({"name", "description", "blueprint_result"}),
    "language": frozenset({"text"}),
    "mission": frozenset({"name"}),
    "faction": frozenset({"name"}),
    "node": frozenset({"name", "system"}),
    "challenge": frozenset({"name", "desc"}),
    "bounty": frozenset({"name", "desc"}),
}
_TABLES = {
    "asset": "name",
    "language": "languages",
    "mission": "mission_types",
    "faction": "factionsData",
    "node": "nodes",
    "challenge": "challenges",
    "bounty": "bounty_jobs",
}


@dataclass(frozen=True)
class TermResult:
    text: str
    entity_id: str
    field: str
    requested_locale: str
    resolved_locale: str | None
    source: str
    source_key: str
    pack_id: str | None = None
    version: str | None = None
    fallback_reason: str | None = None
    source_version: str | None = None
    related_source_keys: tuple[str, ...] = ()

    def display(self) -> str:
        """仅供最终展示边界将缺失状态渲染为本地化提示。"""
        from .ui_messages import ui

        return self.text if self.resolved_locale else ui("term.missing", self.requested_locale)


def _namespace(entity_id: str) -> tuple[str, str]:
    prefix, sep, value = entity_id.partition(":")
    if not sep:
        value = entity_id
        low = value.lower()
        if low.startswith("/lotus/language/"):
            prefix = "language"
        elif value.startswith("MT_"):
            prefix = "mission"
        elif value.startswith(
            ("SolNode", "EventNode", "ClanNode", "SettlementNode", "HubNode", "TauNode")
        ):
            prefix = "node"
        elif low.startswith("/lotus/types/challenges/"):
            prefix = "challenge"
        elif low.startswith("/lotus/types/gameplay/") and "/jobs/" in low:
            prefix = "bounty"
        else:
            prefix = "asset"
    if prefix not in _FIELDS or not value:
        raise ValueError(entity_id)
    if prefix in {"asset", "bounty"}:
        value = value.strip().lower()
    if prefix == "language" and not value.lower().startswith("/lotus/language/"):
        raise ValueError(entity_id)
    return prefix, value


def _valid(value):
    from .de_worldstate import _is_placeholder

    return isinstance(value, str) and bool(value.strip()) and not _is_placeholder(value)


def validate_terms(rows):
    terms = {}
    for entity_id, values in rows.items():
        namespace, key = _namespace(entity_id)
        if (
            not isinstance(values, dict)
            or not values
            or not values.keys() <= _FIELDS[namespace]
            or (namespace, key) in terms
            or any(not isinstance(value, str) for value in values.values())
        ):
            raise ValueError(entity_id)
        terms[namespace, key] = MappingProxyType(values)
    return MappingProxyType(terms)


def validate_indexed_terms(document, *, legacy=True):
    if document.keys() - {"item_aliases"} != {"sources", "values", "bindings", "base_names"}:
        raise ValueError("terms.json")
    sources, rows, bindings, base_names = (
        document[k] for k in ("sources", "values", "bindings", "base_names")
    )
    official = {"pep_tc", "pep_only", "client_tc", "client_en", "base_en"}
    reviewed = {"reviewed_tc", "portable_en"}
    if (
        not isinstance(sources, dict)
        or not sources
        or (
            legacy
            and (
                sources.keys() - reviewed != official
                or sources.keys() & reviewed not in (set(), reviewed)
            )
        )
        or not all(isinstance(v, str) and v for v in sources.values())
        or not isinstance(rows, dict)
        or not isinstance(bindings, dict)
        or not isinstance(base_names, dict)
    ):
        raise ValueError("term index")
    tc_sources = sources.keys() & {"pep_tc", "pep_only", "client_tc", "reviewed_tc"}
    en_sources = sources.keys() & {"client_en", "base_en", "portable_en"}
    values = {}
    for key, row in rows.items():
        if (
            not key.startswith("/")
            or any(ord(ch) < 32 for ch in key)
            or not isinstance(row, list)
            or len(row) != 4
            or not all(isinstance(value, str) for value in row)
            or row[1] not in sources
            or row[3] not in sources
            or (
                legacy
                and (
                    row[1] not in tc_sources
                    or row[3] not in en_sources
                    or (row[1] == "reviewed_tc") != (row[3] == "portable_en")
                    or (row[1] == "reviewed_tc" and not key.startswith("/SDJK/lotus/"))
                )
            )
        ):
            raise ValueError("term value")
        values[key] = tuple(row)
    refs = validate_terms(bindings)
    if any(key not in values for fields in refs.values() for key in fields.values()):
        raise ValueError("term reference")
    if any(
        not key.startswith("/lotus/") or not isinstance(name, str)
        for key, name in base_names.items()
    ):
        raise ValueError("EN name table")
    aliases = document.get("item_aliases", {})
    if not isinstance(aliases, dict):
        raise ValueError("item aliases")
    normalized = {}
    for name, english in aliases.items():
        key = matching.normalize_name(name)
        if not key or (legacy and key.isascii()) or not _valid(english) or key in normalized:
            raise ValueError(f"item alias {name}")
        normalized[key] = english
    return (
        refs,
        MappingProxyType(values),
        MappingProxyType(sources),
        MappingProxyType(base_names),
        MappingProxyType(normalized),
    )


def _source_keys(namespace, key):
    if namespace != "asset" or "/storeitems/" not in key:
        return (key,)
    pieces = key.split("/")
    return tuple(
        dict.fromkeys(
            (
                key,
                *(
                    "/".join(pieces[:i] + pieces[i + 1 :])
                    for i, part in enumerate(pieces)
                    if part == "storeitems"
                ),
                re.sub(r"/storeitems(?=/)", "", key),
            )
        )
    )


def _official(namespace, key, field, lang):
    from .de_worldstate import _load_file, legacy_node_field

    source = f"{_TABLES[namespace]}_{lang}.json"
    if namespace == "faction" and lang == "zh":
        source = "factionsData.json"
    tables = [(source, _load_file(source) or {})]
    if namespace == "asset" and lang == "zh":
        wfcd = "name_zh_wfcd.json"
        tables.append((wfcd, (_load_file(wfcd) or {}).get("names") or {}))
    if namespace == "language" and lang == "zh":
        tables.append(("zh_ext.json", _load_file("zh_ext.json") or {}))
    candidates = _source_keys(namespace, key)
    if namespace == "language" and key.lower() != key:
        candidates += (key.lower(),)
    for source, table in tables:
        for candidate in candidates:
            result = table.get(candidate)
            if isinstance(result, dict):
                result = result.get("value" if namespace == "faction" else field)
            if namespace == "asset" and field != "name":
                continue
            if isinstance(result, str):
                yield result, source, candidate
    if namespace == "node" and lang == "en":
        value, source = legacy_node_field(key, field)
        if value:
            yield value, source, key


_DE_SLOT = re.compile(r"\|([A-Za-z][A-Za-z0-9_]*|[0-9]+)\|")
_DE_FORMAT = re.compile(r"^(?:COLOR(?:_[A-Z_]+)?|NO_COLOR|OPEN_COLOR[0-9]*|CLOSE_COLOR)$")
_BLUEPRINT_NAME = "/Lotus/Language/Items/BlueprintAndItem"


def _indexed_value(value, parameters):
    if not isinstance(value, str):
        return ""
    value = i18n.strip_de_icons(value)
    if parameters:
        value = _DE_SLOT.sub(
            lambda slot: (
                str(parameters[slot[1]])
                if slot[1] in parameters and not _DE_FORMAT.fullmatch(slot[1])
                else slot[0]
            ),
            value,
        )
    if not _valid(value) or any(not _DE_FORMAT.fullmatch(slot) for slot in _DE_SLOT.findall(value)):
        return ""
    return value


def term(
    entity_id: str,
    field: str,
    locale=None,
    *,
    official_only=False,
    parameters=None,
    official_en="",
) -> TermResult:
    """先查同一身份的目标语，再查英文地基，最后返回明确缺失。

    official_en 由持有来源证据的调用方提供，且须对应同一身份与字段。
    """
    requested = i18n.locale_spec(locale).id
    namespace, key = _namespace(entity_id)
    if field not in _FIELDS[namespace]:
        raise ValueError(field)
    candidates = _source_keys(namespace, key)
    target = None if official_only else i18n.locale_view(requested)
    indexed = target if target and target.term_values else None
    if indexed is None and not official_only and requested in i18n.LANGS:
        # 已发繁中包为内建语言补充同一套英文客户端地基。
        indexed = i18n.legacy_chinese_view()
        if indexed is None:
            indexed = next(
                (
                    view
                    for view in i18n.registry().views.values()
                    if view.protocol == 1 and view.spec.wm == "zh-hant" and view.term_values
                ),
                None,
            )
    asset_name = namespace == "asset" and field == "name"
    missing_parameters = False

    def bind(value, args=parameters):
        nonlocal missing_parameters
        if isinstance(value, str) and not value.lstrip().casefold().startswith("[ph]"):
            missing_parameters |= any(
                not _DE_FORMAT.fullmatch(slot) and slot not in (args or {})
                for slot in _DE_SLOT.findall(value)
            )
        return _indexed_value(value, args)

    def result(display, lang, source, source_key, view=None, related=()):
        reason = None
        if lang != requested:
            reason = "missing_parameters" if missing_parameters else "missing_translation"
        return TermResult(
            display,
            entity_id,
            field,
            requested,
            lang,
            source,
            source_key,
            view.pack_id if view else None,
            view.version if view else None,
            reason,
            view.term_sources.get(source) if view else None,
            related,
        )

    def indexed_candidates(view, language):
        offset = 0 if language == view.spec.id else 2
        for candidate in candidates:
            fields = view.terms.get((namespace, candidate), {})
            source_key = candidate if namespace == "language" else fields.get(field)
            if row := view.term_values.get(source_key):
                if display := bind(row[offset]):
                    yield display, row[offset + 1], source_key, ()
        if asset_name and (template := view.term_values.get(_BLUEPRINT_NAME)):
            for candidate in candidates:
                fields = view.terms.get((namespace, candidate), {})
                if result_key := fields.get("blueprint_result"):
                    item = bind(view.term_values[result_key][offset], None)
                    if item and (
                        display := bind(template[offset], {**(parameters or {}), "ITEM": item})
                    ):
                        yield display, template[offset + 1], _BLUEPRINT_NAME, (result_key,)

    if requested != "en":
        if target and target.term_values:
            for display, source, source_key, related in indexed_candidates(target, target.spec.id):
                return result(display, requested, source, source_key, target, related)
        elif target:
            for candidate in candidates:
                value = target.terms.get((namespace, candidate), {}).get(field)
                if display := bind(value):
                    return result(display, requested, "locale_pack", candidate, target)
        if requested == "zh":
            for value, source, source_key in _official(namespace, key, field, requested):
                if display := bind(value):
                    return result(display, requested, source, source_key)

    if indexed and indexed.term_values:
        for display, source, source_key, related in indexed_candidates(indexed, "en"):
            return result(display, "en", source, source_key, indexed, related)
        if asset_name:
            for candidate in candidates:
                if display := bind(indexed.base_names.get(candidate)):
                    return result(display, "en", "base_en", candidate, indexed)
    for value, source, source_key in _official(namespace, key, field, "en"):
        if display := bind(value):
            return result(display, "en", source, source_key)
    if asset_name:
        from .drops import relic_english_asset

        for candidate in candidates:
            if display := bind(relic_english_asset(candidate)):
                return result(display, "en", "legacy_term_ids.json", candidate)
    if display := bind(official_en):
        return result(display, "en", "official_en", key)
    return TermResult(
        "",
        entity_id,
        field,
        requested,
        None,
        "missing",
        key,
        target.pack_id if target else None,
        target.version if target else None,
        "missing_parameters" if missing_parameters else "missing_name",
    )


def language_term(key: str, locale=None, *, parameters=None, official_en="") -> TermResult:
    return term(f"language:{key}", "text", locale, parameters=parameters, official_en=official_en)


def game_label(key: str, zh: str, en: str) -> str:
    """按固定客户端词键显示游戏名称，保留内建语种既有排版。"""
    if i18n.locale_view():
        return language_term(key, official_en=en).display()
    return en if i18n.is_en() else zh


def hard_mode_name() -> str:
    """成就名称以冒号分隔难度和所属区域。"""
    mode = language_term("/Lotus/Language/Emotes/HardmodeEarthEmoteName")
    return re.split("[:：]", mode.text, maxsplit=1)[0]


def tc_mod_name(name: str) -> str:
    if not name or not i18n.locale_view():
        return name
    from .damage_calc import find_mod_exact

    mod = find_mod_exact(name) or {}
    if ref := mod.get("_source_unique_name"):
        result = term(ref, "name")
        if result.resolved_locale:
            return result.text
    return name


_LOCALE_NAME_INDEXES = OrderedDict()
_LOCALE_NAME_INDEX_LOCK = threading.Lock()


def _locale_name_index(view):
    with _LOCALE_NAME_INDEX_LOCK:
        generation = view.generation
        if generation not in _LOCALE_NAME_INDEXES:
            index = {}
            for (namespace, entity), fields in view.terms.items():
                if namespace != "asset" or not entity.startswith("/lotus/") or "name" not in fields:
                    continue
                tc, _, en, _ = view.term_values[fields["name"]]
                tc = _indexed_value(tc, None)
                if not tc:
                    continue
                en = _indexed_value(en, None) or _indexed_value(view.base_names.get(entity), None)
                if en:
                    for name in {tc.casefold(), en.casefold()}:
                        index.setdefault(name, []).append((entity, tc, en))
            exact, compact = {}, {}
            for name, rows in index.items():
                exact[name] = rows
                compact.setdefault(matching.normalize_name(name), set()).update(rows)
            _LOCALE_NAME_INDEXES[generation] = exact, compact
            if len(_LOCALE_NAME_INDEXES) > 4:
                _LOCALE_NAME_INDEXES.popitem(last=False)
        _LOCALE_NAME_INDEXES.move_to_end(generation)
        return _LOCALE_NAME_INDEXES[generation]


def _locale_name_lookup(query: str, view):
    if not view or not view.term_values:
        return (), ""
    exact, compact = _locale_name_index(view)

    def lookup(name):
        return exact.get(name.casefold()) or compact.get(matching.normalize_name(name), ())

    query = query.strip()
    if rows := lookup(query):
        return rows, ""
    prefix = i18n.TC_PRIME_PREFIX if view.spec.formatting.layout == "traditional-chinese" else ""
    base = (
        query[len(prefix) :].strip()
        if prefix and query.startswith(prefix)
        else matching.prime_base(query)
    )
    if base:
        if rows := lookup(base + " Prime"):
            return rows, ""
        if alias := view.item_aliases.get(matching.normalize_name(base)):
            return lookup(alias + " Prime"), ""
    if alias := view.item_aliases.get(matching.normalize_name(query)):
        return lookup(alias), alias
    return (), ""


def tc_name_matches(query: str):
    """保留 DE 物品身份，精确反查官方名、Prime 写法和繁中别名。"""
    rows, _ = _locale_name_lookup(query, i18n.legacy_chinese_view())
    return tuple(sorted(rows, key=lambda row: (row[1], row[2], row[0])))


def tc_name_pairs(query: str):
    return tuple((tc, en) for _, tc, en in tc_name_matches(query))


def locale_name_pairs(query: str):
    rows, _ = _locale_name_lookup(query, i18n.locale_view())
    return tuple(
        (target, english)
        for _, target, english in sorted(rows, key=lambda row: (row[1], row[2], row[0]))
    )


def tc_query_english(query: str) -> str:
    """只解析对应语言表唯一英文值的完整查询槽。"""
    if query.isascii():
        return query
    rows, alias = _locale_name_lookup(query, i18n.legacy_chinese_view())
    names = {en for _, _, en in rows}
    if not names and alias:
        return alias
    return next(iter(names)) if len(names) == 1 else query


def _release_cached_data():
    _LOCALE_NAME_INDEXES.clear()
