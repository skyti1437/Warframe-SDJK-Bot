"""WarframeStat 的整包校验、来源记录和字段归一化。"""

from __future__ import annotations

import json
import math
import re
import time
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from .. import de_worldstate, i18n, source_status
from ..logging_compat import logger

from .catalog import store_item_zh
from .endpoints import DEFAULT_WORLDSTATE_BASE
from .errors import WarframeAPIError, _CJK_RE, _CommunitySnapshotTimeError


def _community_time(value) -> datetime:
    if isinstance(value, str) and not value.strip().lstrip("-").isdecimal():
        stamp = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            raise ValueError("时间戳缺少时区")
        return stamp
    ms = de_worldstate._ms(value)
    if ms is None:
        raise ValueError("时间戳无效")
    return datetime.fromtimestamp(ms / 1000, timezone.utc)


class WorldstateRows(list):
    """保留整包来源身份的列表，不影响既有 formatter 的列表协议。"""

    source = ""


class WarframeStatSource:
    @staticmethod
    def _validate_community_ws(data: Any) -> None:
        try:
            if not isinstance(data, dict):
                raise ValueError("整包不是对象")
            stamp = _community_time(data["timestamp"])
            age = time.time() - stamp.timestamp()
            if age >= source_status.WORLD_TTL or age < -source_status.WORLD_FUTURE:
                raise _CommunitySnapshotTimeError(expired=age >= source_status.WORLD_TTL)
            for key, typ in (
                ("fissures", list),
                ("sortie", dict),
                ("nightwave", dict),
                ("voidTrader", dict),
                ("constructionProgress", dict),
            ):
                if not isinstance(data.get(key), typ):
                    raise ValueError(f"{key} 缺失或结构错误")
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise WarframeAPIError(f"社区世界状态不可用：{exc}") from exc

    @staticmethod
    def _community_node_key(value: str) -> str:
        """按社区节点原值或完整显示名精确反查节点键。"""
        if not value:
            return ""
        stripped = value.strip()
        nodes = de_worldstate._load("solNodes.json") or {}
        localized = de_worldstate.nodes_zh()
        if value in nodes or value in localized:
            return value
        if de_worldstate._NODE_KEY_RE.fullmatch(stripped):
            return stripped
        normalized = re.sub(r"\s*[(（]", " (", value.strip()).replace("）", ")")
        if key := de_worldstate.node_display_keys().get(normalized.casefold()):
            return key
        name, _, system = value.partition("(")
        index = de_worldstate._sol_node_index(nodes)
        if index is not None and "(" in value and system.endswith(")"):
            key = index[2].get((name.strip().lower(), system[:-1].strip().lower()))
            if key:
                return key
        if "(" not in normalized:
            matches = {
                key
                for table in (localized, de_worldstate._load("nodes_en.json") or {})
                for key, info in table.items()
                if info.get("name", "").casefold() == normalized.casefold()
            }
            if matches:
                return matches.pop() if len(matches) == 1 else ""
        if _CJK_RE.search(value):
            for key, info in localized.items():
                name, system = info.get("name"), info.get("system")
                if normalized == (f"{name} ({system})" if system else name):
                    return key
        return next(
            (
                key
                for key, info in nodes.items()
                if isinstance(info, dict) and info.get("value") == value
            ),
            "",
        )

    @staticmethod
    def _community_node_name(value: str) -> str:
        key = WarframeStatSource._community_node_key(value)
        return de_worldstate._node_name(key) if key else value

    def _remember_community_failure(self, key: str, exc: Exception) -> None:
        expired = exc.expired if isinstance(exc, _CommunitySnapshotTimeError) else None
        self._remember_ws(self._ws_failure_until, key, (time.monotonic() + 30, str(exc), expired))

    async def _community_ws_bundle(self, platform: str, *, fallback: bool = True) -> dict:
        # 整包缓存身份同时包含源地址、平台、语言；校验失败不进入缓存。
        self._ensure_open()
        language = i18n.upstream_lang(
            "community", builtin_default="en" if self.language == "en" else "zh"
        )
        url = f"{self.worldstate_base}/{platform}"
        key = f"ws-fallback|{url}|{language}"
        data = None
        reused = False
        cooldown = self._ws_failure_until.get(key)
        if cooldown is not None and time.monotonic() < cooldown[0]:
            _, reason, expired = cooldown
            cached = self._ws_last_good.get(key)
            if cached is not None:
                try:
                    self._validate_community_ws(cached)
                    data = cached
                    reused = True
                except _CommunitySnapshotTimeError as exc:
                    if expired is None:
                        expired = exc.expired
                except WarframeAPIError:
                    pass
            if data is None:
                if expired is not None:
                    raise _CommunitySnapshotTimeError(expired=expired)
                raise WarframeAPIError("社区世界状态暂不可用，请稍后重试") from WarframeAPIError(
                    reason
                )
        try:
            if data is None:
                try:
                    data = await self._fetch_json(
                        url,
                        ttl=30,
                        params={"language": language},
                        retries=1,
                        timeout=10,
                        cache_key=key,
                        headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
                        validator=self._validate_community_ws,
                    )
                    self._ws_failure_until.pop(key, None)
                except WarframeAPIError as exc:
                    # 网络抖动时沿用仍通过原始时间戳校验的最近成功包；不延长其新鲜期。
                    cached = self._ws_last_good.get(key)
                    if cached is None:
                        raise
                    self._validate_community_ws(cached)
                    self._remember_community_failure(key, exc)
                    data = cached
                    reused = True
            self._remember_ws(self._ws_last_good, key, data)
        except (WarframeAPIError, KeyError, ValueError, TypeError, AttributeError) as exc:
            self._remember_community_failure(key, exc)
            if isinstance(exc, _CommunitySnapshotTimeError):
                raise
            raise WarframeAPIError(f"社区世界状态暂不可用：{exc}") from exc

        bundle = await self._parsed_ws_bundle(data, key, fallback=fallback)
        self._world_receipt = source_status.WorldReceipt.read(
            bundle, "community", fallback=fallback, reused=reused
        )
        return bundle

    def _convert_community_ws(self, data: dict, fallback: bool, now: float) -> tuple[dict, float]:
        bundle = dict(data)
        failed = []
        boundaries = []
        now_ms = int(now * 1000)

        def boundary(at):
            if at > now:
                boundaries.append(at)

        def active(row):
            for field in ("activation", "expiry"):
                if (stamp := de_worldstate._ms(row.get(field))) is not None:
                    boundary(stamp / 1000)
            return de_worldstate._in_window(row, now_ms, "activation", "expiry")

        def section(name, convert, value):
            try:
                bundle[name] = convert(value)
            except Exception as exc:  # noqa: BLE001 - 单栏目错误遵循 DE 的 _failed 契约
                logger.warning("社区世界状态栏目 %s 解析失败：%s", name, type(exc).__name__)
                failed.append(name)
                bundle[name] = None

        def locations(rows):
            return [dict(row, node=self._community_node_name(row.get("node", ""))) for row in rows]

        def fissures(rows):
            out = []
            for row in rows:
                row = dict(row)
                for field in ("activation", "expiry"):
                    value = row.get(field)
                    if type(value) in (float, int, dict) or (
                        isinstance(value, str) and value.isdecimal()
                    ):
                        row[field] = de_worldstate._iso(de_worldstate._ms(value))
                node = row.get("node") or ""
                key = self._community_node_key(row.get("nodeKey") or node)
                if not key:
                    key = self._community_node_key(node)
                code = row.get("missionTypeKey") or row.get("missionCode") or ""
                mission, mission_key = de_worldstate.fissure_mission(
                    key,
                    row.get("missionTypeKey"),
                    row.get("missionCode"),
                    row.get("missionKey"),
                    row.get("missionType"),
                )
                out.append(
                    dict(
                        row,
                        node=de_worldstate._node_name(key) if key else node,
                        nodeKey=key or row.get("nodeKey", ""),
                        missionType=mission,
                        missionKey=mission_key,
                        missionCode=code,
                    )
                )
            return out

        def storms(rows):
            out = []
            for row in rows:
                if row.get("isStorm") is True:
                    expiry = _community_time(row["expiry"])
                    end = expiry.timestamp()
                    boundary(end)
                    if (start := de_worldstate._ms(row.get("activation"))) is not None:
                        boundary(start / 1000)
                    if de_worldstate._in_window(row, now_ms, "activation", "expiry"):
                        out.append(
                            dict(row, nodeCn=row["node"], _msLeft=round(end * 1000) - now_ms)
                        )
            out.sort(key=lambda row: row["_msLeft"])
            return out

        def sortie(value):
            if not active(value):
                return {}
            variants = []
            for row in value.get("variants") or []:
                node = row.get("node", "")
                original_key = row.get("nodeKey") or node
                key = self._community_node_key(original_key) or self._community_node_key(node)
                variants.append(
                    dict(
                        row,
                        node=de_worldstate._node_name(key) if key else node,
                        nodeKey=key or original_key,
                        level=de_worldstate.node_level(key) or row.get("level", ""),
                    )
                )
            return dict(value, variants=variants)

        def construction(value):
            projects = []
            for field, (name, en, faction, event) in zip(
                ("fomorianProgress", "razorbackProgress"), de_worldstate._PROJECT_KEYS
            ):
                pct = float(str(value[field]).rstrip("%"))
                if not math.isfinite(pct) or not 0 <= pct <= 100:
                    raise ValueError("舰队进度越界")
                projects.append(
                    dict(
                        name=de_worldstate._construction_project_name(en, name),
                        en=en,
                        faction=faction,
                        event=de_worldstate._construction_project_event(en, event),
                        pct=pct,
                    )
                )
            assaults = []
            for row in data.get("events") or []:
                if (
                    not isinstance(row, dict)
                    or not row.get("victimNode")
                    or row.get("health") is None
                ):
                    continue
                identity = json.dumps(row, ensure_ascii=False).casefold()
                if "fomorian" in identity or "巨人战舰" in identity:
                    project = projects[0]
                elif "razorback" in identity or "利刃豺狼" in identity:
                    project = projects[1]
                else:
                    continue
                raw_health = str(row["health"]).strip()
                try:
                    health = float(raw_health.rstrip("%")) / (
                        100 if raw_health.endswith("%") else 1
                    )
                except ValueError:
                    continue
                if not 0 <= health <= 1:
                    continue
                assaults.append(
                    dict(
                        name=project["name"],
                        en=project["en"],
                        victim=self._community_node_name(row["victimNode"]),
                        health=health,
                        expiry=row.get("expiry") or "",
                    )
                )
            return {
                "projects": projects,
                "assaults": assaults,
                "assaults_unknown": not assaults,
            }

        def trader(value):
            trader = dict(value)
            activation = _community_time(trader["activation"])
            expiry = _community_time(trader["expiry"])
            if activation >= expiry:
                raise ValueError("奸商时间窗口错误")
            trader.update(activation=activation.isoformat(), expiry=expiry.isoformat())
            start, end = activation.timestamp(), expiry.timestamp()
            boundary(start)
            boundary(end)
            trader["active"] = start <= now < end
            character = trader.get("character") or ""
            if "Baro" in character or "Teel" in character:
                trader["character"] = "Baro Ki'Teer"
            trader["location"] = self._community_node_name(trader.get("location", ""))
            inventory = []
            for row in trader.get("inventory") or []:
                item = dict(row)
                store = item.get("uniqueName") or item.get("store") or ""
                item["store"] = store
                if store:
                    item["item"] = (
                        ("" if i18n.is_en() else store_item_zh(store))
                        or de_worldstate.item_name_opt(store)
                        or item.get("item", "")
                    )
                inventory.append(item)
            trader["inventory"] = inventory
            return trader

        def hunt(value):
            if not active(value):
                return {}
            hunt = dict(value)
            variants = hunt.get("variants") or hunt.get("missions") or []
            hunt["variants"] = [
                dict(
                    mission,
                    node=self._community_node_name(mission.get("node", "")),
                    missionType=mission.get("missionType") or mission.get("type", ""),
                    level=de_worldstate.archon_stage_level(index),
                )
                for index, mission in enumerate(variants)
            ]
            boss = hunt.get("boss") or ""
            hunt["bossCode"] = de_worldstate.archon_code(boss)
            hunt["boss"] = de_worldstate.archon_name(boss)
            return hunt

        def prime_vault(value):
            for field in ("activation", "expiry"):
                if (stamp := de_worldstate._ms(value.get(field))) is not None:
                    boundary(stamp / 1000)
            vault = de_worldstate.community_prime_vault(value, now_ms)
            for row in value.get("schedule") or []:
                stamp = de_worldstate._ms(row.get("expiry"))
                if stamp is not None:
                    boundary(stamp / 1000)
            return vault

        section("fissures", fissures, data["fissures"])
        section("voidStorms", storms, bundle["fissures"])
        cetus = data.get("cetusCycle")
        if isinstance(cetus, dict):
            state = cetus.get("state")
            if state not in ("day", "night") and isinstance(cetus.get("isDay"), bool):
                state = "day" if cetus["isDay"] else "night"
            if state in ("day", "night"):
                cetus = dict(cetus, state=state, isDay=state == "day")
                end = de_worldstate._ms(cetus.get("expiry"))
                if end is not None and end <= now_ms:
                    anchor = end + (de_worldstate.CETUS_NIGHT_MS if state == "day" else 0)
                    cetus = de_worldstate.cetus_cycle(anchor, now_ms)
                    cambion = bundle.get("cambionCycle")
                    if (
                        isinstance(cambion, dict)
                        and de_worldstate._ms(cambion.get("expiry")) == end
                    ):
                        bundle["cambionCycle"] = dict(
                            cambion,
                            state="fass" if cetus["isDay"] else "vome",
                            expiry=cetus["expiry"],
                            timeLeft=cetus["timeLeft"],
                        )
                if (end := de_worldstate._ms(cetus.get("expiry"))) is not None:
                    boundary(end / 1000)
                bundle["cetusCycle"] = cetus
                section("earthCycle", de_worldstate.earth_cycle, cetus)
        for field, convert in (
            ("vallisCycle", de_worldstate.vallis_cycle),
            ("duviriCycle", de_worldstate.duviri_cycle),
        ):
            section(field, convert, now_ms)
            if bundle[field]:
                stamp = de_worldstate._ms(bundle[field]["expiry"])
                if stamp is not None:
                    boundary(stamp / 1000)
        for field, convert in (
            ("sortie", sortie),
            ("constructionProgress", construction),
            ("voidTrader", trader),
            ("nightwave", de_worldstate.community_nightwave),
            ("archonHunt", hunt),
            ("calendar", lambda v: de_worldstate.community_calendar(v) if active(v) else {}),
            ("syndicateMissions", de_worldstate.adapt_community_syndicate_missions),
            ("alerts", lambda v: de_worldstate.community_alerts(v, self._community_node_name)),
            (
                "invasions",
                lambda v: de_worldstate.community_invasions(
                    [r for r in v if active(r)], self._community_node_name
                ),
            ),
            ("dailyDeals", de_worldstate.community_daily_deals),
            ("conclaveChallenges", de_worldstate.community_conclave),
            ("flashSales", lambda v: de_worldstate.community_flash_sales(v, now_ms)),
            (
                "descendia",
                lambda v: de_worldstate.community_descendia(v, now_ms) if active(v) else {},
            ),
            ("zarimanCycle", lambda v: de_worldstate.community_cycle("zariman", v)),
            ("news", de_worldstate.community_news),
        ):
            if field in data:
                section(field, convert, data[field])
        if "archimedeas" in data:

            def archimedeas(rows):
                current = sorted(
                    (r for r in rows if active(r)),
                    key=lambda r: de_worldstate._ms(r.get("activation")) or 0,
                    reverse=True,
                )
                return de_worldstate.community_archimedeas(current)

            section("archimedeas", archimedeas, data["archimedeas"])
            if "archimedeas" in failed:
                for name in ("deepArchimedea", "temporalArchimedea"):
                    bundle[name] = None
                    failed.append(name)
            else:
                bundle.update(bundle["archimedeas"])
                bundle["archimedeas"] = data["archimedeas"]
        bundle.pop("goals", None)
        for field, target, convert in (
            (
                "events",
                "goals",
                lambda v: de_worldstate.community_goals(v, self._community_node_name, now_ms),
            ),
            ("vaultTrader", "primeVault", prime_vault),
            ("clanWeeklyInitiative", "clanRewards", de_worldstate.community_clan_rewards),
        ):
            if field in data:
                section(target, convert, data[field])
        section("synthTargets", de_worldstate._parse_synth, {})
        bundle["_failed"] = failed
        label = i18n.format_ui(
            "source.community_default"
            if self.worldstate_base == DEFAULT_WORLDSTATE_BASE
            else "source.community_custom"
        ) + (i18n.format_ui("source.de_fallback") if fallback else "")
        bundle["_source"] = i18n.format_ui(
            "source.snapshot", label=label, timestamp=data["timestamp"]
        )

        # 到期/开售会改变投影中的成员；倒计时文本在读取栏目时按当前秒数计算。
        for row in data.get("events") or []:
            if not isinstance(row, dict):
                continue
            for field in ("activation", "expiry", "gracePeriod"):
                stamp = de_worldstate._ms(row.get(field))
                if stamp is not None:
                    boundary(stamp / 1000)
        return bundle, min(boundaries, default=math.inf)

    @staticmethod
    def _community_value(bundle, endpoint):
        source = bundle["_source"]
        value = deepcopy(bundle[endpoint])
        now_ms = int(time.time() * 1000)
        for row in value if isinstance(value, list) else [value]:
            if isinstance(row, dict):
                for key, expiry in (("timeLeft", "expiry"), ("next_left", "next_expiry")):
                    refresh = key in row or (key == "timeLeft" and endpoint.endswith("Cycle"))
                    stamp = de_worldstate._ms(row.get(expiry)) if refresh else None
                    if stamp:
                        row[key] = de_worldstate._fmt_left(stamp - now_ms)
        if isinstance(value, dict):
            value["_source"] = source
        elif isinstance(value, list):
            value = WorldstateRows(value)
            value.source = source
        return value
