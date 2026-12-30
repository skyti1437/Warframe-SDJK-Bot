"""轮换页的修订记录、观测时间和业务指纹。"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

from .. import paths
from ..logging_compat import logger
from ..rotation_snapshots import _parse_acrithis_observed

from .community import _stamp_dt
from .endpoints import (
    ACRITHIS_WEEK_NAME,
    ROTATION_PAGES,
    ROTATION_REVISIONS_NAME,
    ROTATION_REVISION_API,
)
from .errors import WarframeAPIError
from .merchants import WeeklyMerchants
from .valence import WeaponValence


def _current_valence(source: WeaponValence, data: dict, now: datetime) -> bool:
    """完整性、快照时段、业务值出现时段必须同时满足。"""
    return (
        source.valence_data_complete(data, now)
        and not source.valence_is_stale(data, now)
        and not source.valence_values_stale(data, now)
    )


class RotationSources(WeeklyMerchants, WeaponValence):
    @staticmethod
    def next_weekly_reset(now=None, weekday: int = 0, hour_utc: int = 0) -> str:
        """下一个「周几 HH:00 UTC」的 UTC 时刻（ISO 串）。

        各系统重置点（以 wiki《Reset》总表 + 各页实时倒计时为准）：
          · **周常（Nightwave / Circuit / Netracells / Teshin / Yonta / Cavalero /
            Acrithis 言录使）= 周一 00:00 UTC** —— Update 32.3 起各商人周常也统一到周一
          · 信条（Ergo Glast）/ 终幕（Eleanor）= 每 4 天 00:00 UTC
          · Sortie = 每日 17:00 UTC（夏令 16:00）
          · Baro = 两周一次，周五 9:00 ET（另算）

        ⚠️ 别引用 DE《Update 33.0》那句「Acrithis rotating at Sundays at 00:00 UTC」——
        那是 2023 年初版，已被后续调整覆盖；wiki 现版是 **Monday**。
        一律以 UTC 判定，展示时按用户所选的显示时区换算。
        """
        from datetime import datetime, timedelta, timezone

        now = now or datetime.now(timezone.utc)
        days = (int(weekday) - now.weekday()) % 7
        target = (now + timedelta(days=days)).replace(
            hour=int(hour_utc) % 24, minute=0, second=0, microsecond=0
        )
        if target <= now:
            target += timedelta(days=7)
        return target.isoformat()

    def rotation_expired(self, key: str) -> bool:
        """只读本地有效期，不等待网络锁。即使另一项在回源也能立即返回有效数据。"""
        if key == "natahgasa":
            return self.natahgasa_week_expired()
        if key == "acrichis":
            return self.acrithis_week_expired()
        try:
            rot = json.loads(paths.read_path("rotations.json").read_bytes())
            return not self._valence_ready(rot, datetime.now(timezone.utc))
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
            return True

    def _valence_ready(self, rot: dict, now: datetime) -> bool:
        # 两批锚点相差一天。任何一段不全、到期或缺少数值出现时间都要重新检查。
        for key, since in (("tenet", "valence_values_since"), ("coda", "batch_values_since")):
            part = rot.get(key)
            if (
                not isinstance(part, dict)
                or not part.get(since)
                or not _current_valence(self, part, now)
            ):
                return False
        return True

    def _rotation_lock(self):
        lock = getattr(self, "_valence_refresh_lock", None)
        if lock is None:
            lock = self._valence_refresh_lock = asyncio.Lock()
        return lock

    def _validate_rotation_source(self, key: str, source: str) -> None:
        """传输层接力前先拒绝残缺正文；时效/数值变化仍由采用层判断。"""
        if key == "acrithis":
            parsed = self.parse_acrichis_current(source)
            snap = self._acrichis_snapshot()
            catalog = snap.get("_en_catalog") or {}
            items = parsed.get("items", [])
            if (
                len(set(items)) != 5
                or not set(items) <= set(catalog)
                or _parse_acrithis_observed(parsed.get("observed", "")) is None
            ):
                raise WarframeAPIError("言录使源正文货单/日期不完整或物品未知")
            return
        # 源正文名单以静态骨架为准，损坏/缺行的运行缓存不能缩小校验集合。
        rot = paths.load_json(paths.PKG_DATA / "rotations.json")
        data = rot.get(key) or {}
        groups = [data.get("items", [])] if key == "tenet" else data.get("batches", [])
        if not groups or any(not items for items in groups):
            raise WarframeAPIError("缺少本地效价武器名单，不能校验源页")
        parsed = self.parse_wikitext(source)
        for index, items in enumerate(groups):
            rows = parsed["tenet"] if key == "tenet" else parsed["coda"].get(index + 1, [])
            self._valence_table(rows, {item["en"] for item in items})

    @classmethod
    def _wiki_revision_pages(cls, raw) -> dict:
        """区分 MediaWiki API 错误与正常页面，防 HTTP 200 错误对象静默变成空表。"""
        payload = cls._wiki_json(raw)
        if not isinstance(payload, dict):
            raise WarframeAPIError("wiki API invalid-response：响应不是对象")
        if "error" in payload:
            error = payload["error"]
            code = (
                str(error.get("code", "unknown-error"))
                if isinstance(error, dict)
                else "unknown-error"
            )
            info = str(error.get("info", ""))[:160] if isinstance(error, dict) else str(error)[:160]
            raise WarframeAPIError(f"wiki API {code}：{info}")
        query = payload.get("query")
        pages = query.get("pages") if isinstance(query, dict) else None
        if (
            not isinstance(pages, dict)
            or not pages
            or any(not isinstance(page, dict) for page in pages.values())
        ):
            raise WarframeAPIError("wiki API invalid-response：缺少有效 query.pages 对象")
        return pages

    def _rotation_observations(self) -> dict:
        # 不走种子回落；此文件只能存在于 plugin_data，开发树离线调用不创建包文件。
        target = paths.run_dir() / ROTATION_REVISIONS_NAME
        value = self._load_json_file(target)
        if not isinstance(value, dict) or not isinstance(value.get("pages", {}), dict):
            return {}
        valid = {}
        for key, record in value.get("pages", {}).items():
            if (
                key in ROTATION_PAGES
                and isinstance(record, dict)
                and type(record.get("revid")) is int
                and record["revid"] > 0
                and _stamp_dt(record.get("timestamp")) is not None
            ):
                valid[key] = record
        return {"pages": valid}

    def _rotation_source_not_older(self, key, revision, fingerprint=None) -> bool:
        record = (self._rotation_observations().get("pages") or {}).get(key) or {}
        previous = _stamp_dt(record.get("timestamp"))
        if previous is None:
            return True
        if revision is None or revision < previous:
            return False
        if revision == previous and fingerprint is not None:
            return fingerprint == record.get("source_fingerprint", record.get("fingerprint"))
        return True

    def _source_fingerprint(self, key, source):
        if key == "acrithis":
            parsed = self.parse_acrichis_current(source)
            snap = self._acrichis_snapshot()
            catalog = snap.get("_en_catalog") or {}
            values = self._offering_values([catalog[name] for name in parsed.get("items", [])])
        else:
            parsed = self.parse_wikitext(source)
            values = (
                self.valence_values(parsed["tenet"])
                if key == "tenet"
                else [self.valence_values(rows) for _, rows in sorted(parsed["coda"].items())]
            )
        return json.dumps(values, ensure_ascii=False, separators=(",", ":"))

    def _processed_source_unchanged(self, key, fingerprint) -> bool:
        record = (self._rotation_observations().get("pages") or {}).get(key) or {}
        return fingerprint == record.get("source_fingerprint", record.get("fingerprint"))

    def _rotation_fingerprint(self, key, data=None) -> str:
        if data is None:
            name = ACRITHIS_WEEK_NAME if key == "acrithis" else "rotations.json"
            data = self._load_json_file(paths.read_path(name)) or {}
            if key != "acrithis":
                data = data.get(key) or {}
        if key == "acrithis":
            value = self._offering_values(data.get("items"))
        elif key == "tenet":
            value = self.valence_values(data.get("items"))
        else:
            value = [self.valence_values(items) for items in data.get("batches") or []]
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))

    def _rotation_fresh(self, key) -> bool:
        if key == "acrithis":
            return not self.acrithis_week_expired()
        rot = self._load_json_file(paths.read_path("rotations.json")) or {}
        data = rot.get(key) or {}
        # 不能让三项检查分别取时跨过批次边界。
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)
        return bool(data.get("epoch")) and _current_valence(self, data, now)

    async def check_rotation_revisions(self) -> dict[str, str]:
        """批量观察三页修订；候选只取固定 revid 正文，失败/未更新不推进处理游标。

        fresh=正文业务值相同且本地有效；unchanged=已处理同版且本地仍有效；
        refreshed=采用有效更新；not-updated=旧版本/旧业务值/未完整换轮；failed=本页失败。
        """
        self._ensure_open()
        async with self._rotation_lock():
            return await self._check_rotation_revisions_locked()

    async def _check_rotation_revisions_locked(self) -> dict[str, str]:
        from datetime import datetime, timezone

        self._ensure_open()
        generation = self._community_generation
        results = dict.fromkeys(ROTATION_PAGES, "failed")
        if paths.run_dir() == paths.PKG_DATA:
            return results
        try:
            raw = await self.fetch_wiki_source(ROTATION_REVISION_API, ttl=0)
            self._ensure_open()
            if generation != self._community_generation:
                return results
            pages = self._wiki_revision_pages(raw)
            metadata = {}
            for page in pages.values():
                title = page.get("title", "").replace("_", " ")
                if title not in ROTATION_PAGES.values() or page.get("missing") is not None:
                    continue
                revisions = page.get("revisions") or []
                if len(revisions) != 1:
                    continue
                rev = revisions[0]
                number, stamp = rev.get("revid"), _stamp_dt(rev.get("timestamp"))
                if (
                    isinstance(number, bool)
                    or not isinstance(number, int)
                    or number <= 0
                    or stamp is None
                    or stamp > datetime.now(timezone.utc)
                    or not str(rev.get("timestamp", "")).endswith(("Z", "+00:00"))
                ):
                    continue
                metadata[title] = (number, stamp)
            missing = sorted(set(ROTATION_PAGES.values()) - set(metadata))
            if missing:
                logger.warning("轮换修订元数据缺少有效页面：%s", "、".join(missing))
        except Exception as exc:  # noqa: BLE001 - 每轮元数据失败留给定时兜底
            self._ensure_open()
            logger.warning("轮换源页修订查询失败：%s", exc)
            return results
        state = self._rotation_observations()
        records = state.setdefault("pages", {})
        for key, title in ROTATION_PAGES.items():
            if title not in metadata:
                continue
            number, stamp = metadata[title]
            previous = records.get(key) or {}
            if number < previous.get("revid", 0):
                results[key] = "not-updated"
                continue
            if number == previous.get("revid") and _stamp_dt(previous.get("timestamp")) != stamp:
                continue
            if number == previous.get("revid"):
                # 已成功处理的固定正文不会变化；社区/管理员后续更正不能被旧版本回滚。
                results[key] = "unchanged" if self._rotation_fresh(key) else "not-updated"
                continue
            try:
                # API 按 revid 精确取正文，随后核对回包 id/时间/标题，拒绝缓存串版。
                url = (
                    "https://wiki.warframe.com/api.php?action=query&prop=revisions"
                    f"&revids={number}&rvprop=ids|timestamp|content&rvslots=main&format=json"
                )

                def fixed_source(response):
                    body_pages = self._wiki_revision_pages(response)
                    if len(body_pages) != 1:
                        raise WarframeAPIError("固定修订正文缺页")
                    page = next(iter(body_pages.values()))
                    rev = (page.get("revisions") or [{}])[0]
                    if (
                        page.get("title", "").replace("_", " ") != title
                        or rev.get("revid") != number
                        or _stamp_dt(rev.get("timestamp")) != stamp
                    ):
                        raise WarframeAPIError("固定修订正文与元数据不一致")
                    source = (rev.get("slots") or {}).get("main", {}).get("*")
                    if not isinstance(source, str) or not source:
                        raise WarframeAPIError("固定修订正文为空")
                    self._validate_rotation_source(key, source)
                    return source

                raw = await self.fetch_wiki_source(url, ttl=0, validator=fixed_source)
                self._ensure_open()
                if generation != self._community_generation:
                    return results
                source = fixed_source(raw)
                if key == "acrithis":
                    snap = self._acrichis_snapshot()
                    status = self._adopt_acrichis_source(
                        snap, source, stamp, self.acrithis_week_expired()
                    )
                else:
                    status = self._adopt_valence_revision(key, source, stamp)
                results[key] = status
                if status in ("fresh", "refreshed", "unchanged"):
                    self._ensure_open()
                    if paths.run_dir() == paths.PKG_DATA:
                        raise WarframeAPIError("未设置 plugin_data，不能写修订观测件")
                    record = {
                        "revid": number,
                        "timestamp": stamp.isoformat(),
                        "fingerprint": self._rotation_fingerprint(key),
                        "source_fingerprint": self._source_fingerprint(key, source),
                    }
                    updated = {**records, key: record}
                    paths.atomic_write_text(
                        paths.write_path(ROTATION_REVISIONS_NAME),
                        json.dumps({"pages": updated}, ensure_ascii=False, indent=1),
                    )
                    records[key] = record
            except Exception as exc:  # noqa: BLE001 - 单页失败不挡其它页；取消传播
                self._ensure_open()
                logger.warning("%s修订 %s 未采用：%s", title, number, exc)
                results[key] = "failed"
        return results
