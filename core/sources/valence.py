"""信条与终幕的效价轮换。校验时段、当期武器与来源时间。"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Optional

from .. import paths, rotation_snapshots
from ..logging_compat import logger
from ..rotation_snapshots import (
    community_valence_newer,
    parse_community_valence,
    parse_wfhelper_valence,
)

from .community import _stamp_dt
from .endpoints import (
    COMMUNITY_VALENCE_URLS,
    ROTATION_PAGES,
    VALENCE_REVISION_API,
    WFHELPER_VALENCE_URL,
    WIKI_RAW_CODA,
    WIKI_RAW_TENET,
)
from .errors import WarframeAPIError, _CommunitySnapshotRejected


class WeaponValence:
    @staticmethod
    def _valence_since(
        old_vals, items, recorded, legacy, revision, fallback, data, now, half, page
    ):
        """共用数值采用口径；无关修订保留最早时刻，跨轮百分比半更不续鲜。"""
        from datetime import datetime, timedelta

        values = WeaponValence.valence_values(items)
        same = values == old_vals
        epoch = datetime.fromisoformat(data["epoch"])
        period = timedelta(hours=int(data.get("period_hours", 96)))
        window = epoch + (now - epoch) // period * period
        previous = _stamp_dt(recorded or legacy)
        if (
            not same
            and old_vals
            and len(values) == len(old_vals)
            and previous is not None
            and previous < window
            and all(e not in ("None", "") for _, e, _ in old_vals)
            and [v[:2] for v in values] == [v[:2] for v in old_vals]
        ):
            same = True
            half.append(page)
        if same and recorded:
            return recorded
        stamp = revision.replace(microsecond=0).isoformat() if revision else None
        if not same:
            return stamp or fallback
        candidates = [t for t in (stamp, legacy) if _stamp_dt(t) is not None]
        return min(candidates, key=_stamp_dt) if candidates else fallback

    @staticmethod
    def _valence_table(rows, expected):
        """固定修订正文必须给出恰好一组合法数值，禁止重复/残缺/非有限加成。"""
        names = [row.get("en") for row in rows]
        if len(names) != len(set(names)) or set(names) != set(expected):
            raise WarframeAPIError("修订正文武器名单不完整或重复")
        for row in rows:
            value = row.get("bonus")
            if not rotation_snapshots.valid_stat(row.get("element"), value):
                raise WarframeAPIError("修订正文元素或加成无效")
        return {row["en"]: (row["element"], row["bonus"]) for row in rows}

    def _adopt_valence_revision(self, key, source, revision) -> str:
        from datetime import datetime, timezone

        rot = self._restore_valence_skeleton(
            json.loads(paths.read_path("rotations.json").read_text(encoding="utf-8"))
        )
        data = rot[key]
        parsed = self.parse_wikitext(source)
        now = datetime.now(timezone.utc)
        stamp = revision.isoformat()
        if self.valence_is_stale({**data, "valence_snapshot": stamp}, now):
            return "not-updated"
        groups = [data["items"]] if key == "tenet" else data["batches"]
        tables = []
        for idx, items in enumerate(groups):
            rows = parsed["tenet"] if key == "tenet" else parsed["coda"].get(idx + 1, [])
            tables.append(self._valence_table(rows, [it["en"] for it in items]))
        if not self._rotation_source_not_older(key, revision):
            return "not-updated"
        fingerprint = self._source_fingerprint(key, source)
        if self._processed_source_unchanged(
            key, fingerprint
        ) and fingerprint != self._rotation_fingerprint(key, data):
            return "unchanged" if self._rotation_fresh(key) else "not-updated"
        old_snapshot = data.get("valence_snapshot")
        sinces = (
            [data.get("valence_values_since")]
            if key == "tenet"
            else list(data.get("batch_values_since") or [])
        )
        sinces += [None] * (len(groups) - len(sinces))
        record = (self._rotation_observations().get("pages") or {}).get(key) or {}
        try:
            previous_source = json.loads(
                record.get("source_fingerprint", record.get("fingerprint", "null"))
            )
        except (TypeError, ValueError):
            previous_source = None
        previous_groups = previous_source if key == "coda" else [previous_source]
        half = []
        changed = False
        pending = False
        for idx, items in enumerate(groups):
            candidate_values = self.valence_values(
                [
                    {"en": name, "element": values[0], "bonus": values[1]}
                    for name, values in tables[idx].items()
                ]
            )
            if (
                isinstance(previous_groups, list)
                and idx < len(previous_groups)
                and json.loads(json.dumps(candidate_values)) == previous_groups[idx]
            ):
                # 只另一批被编辑时，本批正文仍是已处理旧值，不能覆回社区/管理员的更正。
                continue
            old = self.valence_values(items)
            if not self._rotation_source_not_older(key, revision) or (
                _stamp_dt(sinces[idx]) and revision < _stamp_dt(sinces[idx])
            ):
                # 此组已由更晚来源更正；保留它，不能算整页已处理。
                pending = pending or self.valence_values(items) != self.valence_values(
                    [
                        {"en": name, "element": values[0], "bonus": values[1]}
                        for name, values in tables[idx].items()
                    ]
                )
                continue
            replacements = [
                {**it, "element": tables[idx][it["en"]][0], "bonus": tables[idx][it["en"]][1]}
                for it in items
            ]
            if self.valence_values(replacements) == old:
                # 页面其它字段或另一批改变不能给本组更新时间；首次同值也不写业务文件。
                continue
            since = self._valence_since(
                old,
                replacements,
                sinces[idx],
                data.get("valence_snapshot"),
                revision,
                stamp,
                data,
                now,
                half,
                ROTATION_PAGES[key],
            )
            if half:
                # 跨轮只改百分比：标记本页未完整更新，本轮暂不采用。
                half.clear()
                pending = True
                continue
            items[:] = replacements
            sinces[idx] = since
            changed = True
        if not changed:
            return (
                "not-updated"
                if (
                    pending
                    or self.valence_is_stale(data, now)
                    or self.valence_values_stale(data, now)
                )
                else "fresh"
            )
        if key == "tenet":
            data["valence_values_since"] = sinces[0]
        else:
            data["batch_values_since"] = sinces
        previous_snapshot = _stamp_dt(old_snapshot)
        data["valence_snapshot"] = (
            old_snapshot
            if previous_snapshot is not None and previous_snapshot > revision
            else stamp
        )
        data["valence_source"] = "wiki 固定修订源页 wikitext"
        # 未变批 since 保留；若升级前缺 since，以旧快照填充，不能借另一批变化续鲜。
        if key == "coda":
            data["batch_values_since"] = [value or old_snapshot for value in sinces]
        if pending or self.valence_is_stale(data, now) or self.valence_values_stale(data, now):
            # 不写未完整采用的部分页：否则无processed游标时旧兜底可能覆回这部分值。
            return "not-updated"
        self._ensure_open()
        paths.atomic_write_text(
            paths.write_path("rotations.json"),
            json.dumps(rot, ensure_ascii=False, indent=1),
            mode=0o644,
        )
        return "refreshed"

    @staticmethod
    def valence_is_stale(data: dict, now=None) -> bool:
        """该段的效价快照是否已过期（不在当前轮次窗口内）。

        窗口 = ``epoch + floor((now - epoch) / period) * period``；
        快照缺失或时间串不可解析都算过期（宁可重抓，也别拿坏值当新鲜）。
        """
        from datetime import datetime, timedelta, timezone

        now = now or datetime.now(timezone.utc)
        try:
            epoch = rotation_snapshots.timestamp(data["epoch"])
            hours = data.get("period_hours", 96)
            if isinstance(hours, bool) or int(hours) <= 0:
                return True
            period = timedelta(hours=int(hours))
            win = epoch + (now - epoch) // period * period
            dt = rotation_snapshots.timestamp(data["valence_snapshot"])
            return not (win <= dt < win + period and dt <= now + timedelta(days=1))
        except (KeyError, TypeError, ValueError, OverflowError):
            return True

    @classmethod
    def valence_data_complete(cls, data: dict, now=None) -> bool:
        """静态商品骨架完整，且当前在售组具有合法值；非当前终幕批允许无值。"""
        import math
        from datetime import datetime, timedelta, timezone

        try:
            if not isinstance(data, dict):
                return False
            period_hours = data.get("period_hours", 96)
            if (
                isinstance(period_hours, bool)
                or not isinstance(period_hours, (int, float))
                or not math.isfinite(period_hours)
                or period_hours <= 0
            ):
                return False
            batches = data.get("batches")
            if "batches" in data:
                if not isinstance(batches, list) or len(batches) != 2:
                    return False
                groups, size = batches, 7
            else:
                groups, size = [data.get("items")], 5
            names = []
            for group in groups:
                if not isinstance(group, list) or len(group) != size:
                    return False
                for row in group:
                    if (
                        not isinstance(row, dict)
                        or not isinstance(row.get("en"), str)
                        or not row["en"].strip()
                    ):
                        return False
                    names.append(row["en"])
            if len(names) != len(set(names)):
                return False
            seed = paths.load_json(paths.PKG_DATA / "rotations.json")
            expected_groups = seed["coda"]["batches"] if batches else [seed["tenet"]["items"]]
            if any(
                {row["en"] for row in group} != {row["en"] for row in expected}
                for group, expected in zip(groups, expected_groups)
            ):
                return False
            if batches:
                now = now or datetime.now(timezone.utc)
                epoch = datetime.fromisoformat(data["epoch"])
                period = timedelta(hours=period_hours)
                passed = int((now - epoch) // period)
                rows = batches[(int(data.get("anchor_idx", 0)) + passed) % len(batches)]
            else:
                rows = groups[0]
            cls._valence_table(rows, [row["en"] for row in rows])
            return True
        except (
            KeyError,
            TypeError,
            ValueError,
            OverflowError,
            ZeroDivisionError,
            WarframeAPIError,
        ):
            return False

    @staticmethod
    def _restore_valence_skeleton(rot: dict) -> dict:
        """缺行缓存按包内静态商品表补回；保留同名已有值，采用源验证成功后才落盘。"""
        import copy

        seed = paths.load_json(paths.PKG_DATA / "rotations.json")
        for key in ("tenet", "coda"):
            data = rot.get(key)
            if not isinstance(data, dict):
                data = rot[key] = copy.deepcopy(seed[key])
            field = "items" if key == "tenet" else "batches"
            old_groups = [data.get(field)] if key == "tenet" else data.get(field)
            old_groups = old_groups if isinstance(old_groups, list) else []
            known = {
                row["en"]: row
                for group in old_groups
                if isinstance(group, list)
                for row in group
                if isinstance(row, dict) and isinstance(row.get("en"), str)
            }
            source_groups = [seed[key][field]] if key == "tenet" else seed[key][field]
            groups = copy.deepcopy(source_groups)
            for group in groups:
                for row in group:
                    cached = known.get(row["en"], {})
                    try:
                        WeaponValence._valence_table([cached], [row["en"]])
                    except WarframeAPIError:
                        continue
                    row["element"], row["bonus"] = cached["element"], cached["bonus"]
            data[field] = groups[0] if key == "tenet" else groups
        return rot

    @staticmethod
    def valence_values(items) -> list:
        """一组武器的数值指纹（武器名 + 元素 + 加成），用来判断「换轮后数值到底变没变」。"""
        return sorted(
            (
                str(it.get("en")),
                str(it.get("element")),
                format(it["bonus"], ".12g")
                if isinstance(it.get("bonus"), (int, float))
                and not isinstance(it.get("bonus"), bool)
                else str(it.get("bonus")),
            )
            for it in items or []
        )

    @staticmethod
    def valence_values_stale(data: dict, now=None) -> bool:
        """保留早期调用入口，源刷新与卡片共用同一份换轮判断。"""
        from datetime import datetime, timezone

        return rotation_snapshots.valence_values_stale(data, now or datetime.now(timezone.utc))

    @staticmethod
    def coda_anchor_for(observed_idx: int, epoch, period_hours: int, now, n_batches: int) -> int:
        """由「wiki 上观测到的当前批」反解 ``anchor_idx``。

        ★ 卡面用的是 ``(anchor_idx + 换轮次数) % 批数``，所以 anchor_idx 是
        **相位基准**，不等于「当前批的下标」。旧代码直接存 ``anchor_idx = bi``，
        换轮次数一前进就整体错位一批（09-20 实测：B 批生效时会被算成 A 批）。
        """
        from datetime import timedelta

        passed = int((now - epoch) // timedelta(hours=int(period_hours)))
        return (observed_idx - passed) % n_batches

    def _validate_community_valence(self, payload: dict, rot: dict) -> None:
        """逐通道采用闸门；拒绝旧段、禁止任一段回退，并保留源时间戳。"""
        from datetime import datetime, timezone

        parsed = parse_community_valence(payload)
        snaps = parsed["snapshots"]
        now = datetime.now(timezone.utc)
        for sect in ("tenet", "coda"):
            data = rot.get(sect) or {}
            if data.get("epoch") and self.valence_is_stale(
                {**data, "valence_snapshot": snaps[sect]}, now
            ):
                raise _CommunitySnapshotRejected("stale", f"{sect} 段属于上一轮", snaps[sect])
        rotation_snapshots.verify_lineup(parsed, rot, now)
        older = [
            sect
            for sect in ("tenet", "coda")
            if not community_valence_newer(
                snaps[sect], (rot.get(sect) or {}).get("valence_snapshot", "")
            )
            and rotation_snapshots.timestamp(snaps[sect])
            != rotation_snapshots.timestamp((rot.get(sect) or {}).get("valence_snapshot", ""))
        ]
        newer = [
            sect
            for sect in ("tenet", "coda")
            if community_valence_newer(
                snaps[sect], (rot.get(sect) or {}).get("valence_snapshot", "")
            )
        ]
        if older or not newer:
            reason = "远端分段快照不比本地新" + ("：" + "、".join(older) if older else "")
            raise _CommunitySnapshotRejected("fresh", reason, parsed["snapshot"])

    async def _community_valence_parsed(self, rot: dict) -> Optional[dict]:
        """读取首个可采用的社区快照；旧镜像或旧缓存不能挡住后续新源。"""
        generation = self._community_generation
        payload = await self._community_json(
            COMMUNITY_VALENCE_URLS,
            validator=lambda data: self._validate_community_valence(data, rot),
        )
        if generation != self._community_generation or payload is None:
            return None
        try:
            # 保留入口末端复验，防止获取过程中跨轮次或旧调用方绕过逐源校验。
            self._validate_community_valence(payload, rot)
            return parse_community_valence(payload)
        except _CommunitySnapshotRejected as exc:
            self._note_comm("valence.json", exc.result, str(exc), exc.stamp)
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            logger.warning("社区元素加成快照校验不过：%s", exc)
            stamp = payload.get("published_at") if isinstance(payload, dict) else None
            self._note_comm("valence.json", "invalid", exc, stamp)
        return None

    async def _wfhelper_valence_parsed(self) -> Optional[dict]:
        """WFHelper 元素加成（开关打开时才调用）；取不到 / 校验不过返回 None。"""
        try:
            data = await self._fetch_json(WFHELPER_VALENCE_URL, ttl=0, timeout=15.0, retries=0)
            return parse_wfhelper_valence(data)
        except Exception as exc:  # noqa: BLE001 - 第三方通道失败只降级，不阻断
            logger.info("WFHelper 元素加成不可用（%s），改用社区快照", exc)
            return None

    async def _valence_fallback(self, rot: dict) -> tuple[str, Optional[dict]]:
        """源页抓不到时的兜底：WFHelper（开关打开时）→ 社区快照。返回 ``(通道, 结果)``。"""
        generation = self._community_generation
        if self.wfhelper_valence:
            w = await self._wfhelper_valence_parsed()
            if generation != self._community_generation or not self.wfhelper_valence:
                return "wfhelper", None
            if w is not None:
                try:
                    rotation_snapshots.verify_lineup(w, rot, datetime.now(timezone.utc), both=True)
                except (ValueError, TypeError, KeyError, OverflowError):
                    logger.info("WFHelper 货单与当前轮换不匹配，尝试社区快照")
                else:
                    return "wfhelper", w
        return "community", await self._community_valence_parsed(rot)

    async def refresh_valence(self, community_only: bool = False, force: bool = False) -> str:
        """检查并刷新信条/终幕元素加成快照。

        ★ 2026-10-15 数据源改为**源页 wikitext**（``Coda_Weapons`` /
        ``Tenet_Weapons`` 的 ``?action=raw``）。原先走 Reset **渲染页**，而那段是
        ``{{#lst:}}`` 跨页嵌入、受 MediaWiki 解析缓存影响 —— 换批当天会吐**旧表**
        （2026-10-15 事故：对齐到 00:05 的刷新抓到上一批，anchor 反解成 1、整轮
        数据钉死）。源页是真源、无解析缓存，且 **A/B 两批同页全量** ⇒ 两批都能
        填值（旧实现只填当前批、把另一批的 element/bonus 清空）。
        当前批**由 epoch+anchor 计算**（``(anchor_idx + 换轮次数) % 批数``），不再
        从页面反解 —— 页面那份不可靠；anchor_idx 是**相位基准**，只在首次标定时改。

        ``community_only=True``（后台的独立社区轮询模式）：**不碰
        FlareSolverr**，直接用公开仓社区快照；取不到就返回 "no-community" 静默跳过。

        幂等：快照仍在当前 96h 轮次内则直接返回「fresh」不动文件；``force=True``（面板「从源头
        重抓」）跳过这道门，其余校验（解析完整、数值未更新判定）照旧。
        校验失败（解析残缺）抛异常，绝不写半成品。
        """
        # 后台社区刷新与面板源页重抓共用同一把资源锁，避免先读的旧快照后写覆盖新值。
        # async with 同时保证异常或取消后释放；其它资源的刷新不占此锁。
        self._ensure_open()
        generation = self._community_generation
        async with self._rotation_lock():
            self._ensure_open()
            if generation != self._community_generation:
                return "no-community"
            if force:
                self._forget_rotation_http("valence")
            return await self._refresh_valence_locked(community_only=community_only, force=force)

    async def _refresh_valence_locked(
        self, community_only: bool = False, force: bool = False
    ) -> str:
        from datetime import datetime, timedelta, timezone

        # 效价刷新只能写插件运行目录；离线客户端未注入目录时不得改包内种子。
        if paths.run_dir().resolve() == paths.PKG_DATA.resolve():
            logger.warning("效价刷新未注入运行目录，已跳过以保护包内静态数据")
            return "failed"
        generation = self._community_generation
        rot_path = paths.read_path("rotations.json")
        rot = json.loads(rot_path.read_text(encoding="utf-8"))
        now = datetime.now(timezone.utc)
        if not force and self._valence_ready(rot, now):
            self._note_comm("valence.json", "local_ok", "本地快照在本轮窗口内")
            return "fresh"

        rot = self._restore_valence_skeleton(rot)
        pinned_fallback = False
        if not community_only and self._rotation_observations().get("pages"):
            result = await self._check_rotation_revisions_locked()
            if generation != self._community_generation:
                return "no-community"
            states = [result[key] for key in ("tenet", "coda")]
            if all(state in {"fresh", "unchanged", "refreshed"} for state in states):
                return "refreshed (revision)" if "refreshed" in states else "fresh"
            # 某页已成功落盘，兜底必须重新读最新副本，不能用本轮最早读取的旧rot覆盖。
            rot = self._restore_valence_skeleton(
                json.loads(paths.read_path("rotations.json").read_text(encoding="utf-8"))
            )
            pinned_fallback = True
        tenet_data = rot.get("tenet") or {}
        coda_data = rot.get("coda") or {}
        labels = coda_data.get("batch_label") or ["A", "B"]
        batches = coda_data.get("batches") or []
        if len(batches) != len(labels):
            raise WarframeAPIError("valence 批次表与标签数不一致")

        used_community = used_wfhelper = False
        revs: dict = {}  # 源页最近修订时间（只在直抓源页时查；兜底通道没有）
        # 归一形：tenet {en: (elem, pct)}、coda {批次号(1-based): {en: (elem, pct)}}
        if community_only or pinned_fallback:
            if pinned_fallback:
                kind, raw = "community", await self._community_valence_parsed(rot)
            else:
                kind, raw = await self._valence_fallback(rot)
            if raw is None:
                if pinned_fallback:
                    return "not-updated unverified-source"
                if (
                    kind == "community"
                    and force
                    and self._valence_ready(rot, now)
                    and self.community_log.get("valence.json", {}).get("result") == "fresh"
                ):
                    return "fresh"
                return "no-community"
            used_community, used_wfhelper = kind == "community", kind == "wfhelper"
        else:
            try:
                ttl = 0 if force else 600
                p_coda_source = await self.fetch_wiki_source(
                    WIKI_RAW_CODA,
                    ttl=ttl,
                    validator=lambda source: self._validate_rotation_source("coda", source),
                )
                p_tenet_source = await self.fetch_wiki_source(
                    WIKI_RAW_TENET,
                    ttl=ttl,
                    validator=lambda source: self._validate_rotation_source("tenet", source),
                )
                p_coda = self.parse_wikitext(p_coda_source)
                p_tenet = self.parse_wikitext(p_tenet_source)
                raw = None
                revs = await self._wiki_revisions(VALENCE_REVISION_API, "元素加成")
            except Exception as exc:  # noqa: BLE001
                # ★ 没部署 / 连不上 FlareSolverr 时的兜底：读公开仓 bot-data 的
                #   社区快照（同一份 wiki 数据，由有 FS 的那台机器发布）。校验不过
                #   就照旧抛错（调用方降级），绝不采用残缺或更旧的数据。
                if generation != self._community_generation:
                    return "no-community"
                logger.info("元素加成源页不可用（%s），尝试兜底通道", exc)
                kind, raw = await self._valence_fallback(rot)
                if raw is None:
                    if generation != self._community_generation or kind == "wfhelper":
                        return "no-community"
                    raise
                used_community, used_wfhelper = kind == "community", kind == "wfhelper"

        if generation != self._community_generation or (
            used_wfhelper and not self.wfhelper_valence
        ):
            return "no-community"
        if used_wfhelper:
            coda = {labels.index(b) + 1: m for b, m in raw["coda"].items() if b in labels}
            if not coda:
                raise WarframeAPIError(f"WFHelper 批次标注异常：{sorted(raw['coda'])!r}")
            parsed = {"tenet": raw["tenet"], "coda": coda}
        elif used_community:
            cb = raw.get("coda_batch") or ""
            if cb not in labels:
                raise WarframeAPIError(f"valence 批次标注异常：{cb!r}")
            parsed = {"tenet": raw["tenet"], "coda": {labels.index(cb) + 1: raw["coda"]}}
        else:
            parsed = {
                "tenet": {it["en"]: (it["element"], it["bonus"]) for it in p_tenet["tenet"]},
                "coda": {
                    idx: {it["en"]: (it["element"], it["bonus"]) for it in items}
                    for idx, items in p_coda["coda"].items()
                },
            }
            if not parsed["tenet"]:  # 兜底：源文件顺序与预期相反也能解析
                parsed["tenet"] = {it["en"]: (it["element"], it["bonus"]) for it in p_coda["tenet"]}
            if not parsed["coda"]:
                parsed["coda"] = {
                    idx: {it["en"]: (it["element"], it["bonus"]) for it in items}
                    for idx, items in p_tenet["coda"].items()
                }

        want_t = {it.get("en") for it in tenet_data.get("items") or []}
        if not want_t or not want_t <= set(parsed["tenet"]):
            raise WarframeAPIError(f"valence 解析不全：tenet 缺 {want_t - set(parsed['tenet'])}")

        # 当前批 = **计算**（anchor_idx 是相位基准；不读页面 —— 页面那份受缓存影响不可靠）
        epoch = datetime.fromisoformat(coda_data["epoch"])
        period = timedelta(hours=int(coda_data.get("period_hours", 96)))
        passed = int((now - epoch) // period)
        bi = (int(coda_data.get("anchor_idx", 0)) + passed) % len(batches)
        want_c = {it.get("en") for it in batches[bi]}
        if not want_c <= set(parsed["coda"].get(bi + 1, {})):
            raise WarframeAPIError(
                f"valence 解析不全：coda {labels[bi]} 批缺 "
                f"{want_c - set(parsed['coda'].get(bi + 1, {}))}"
            )

        snap = now.replace(microsecond=0).isoformat()
        if used_community and raw.get("snapshot"):
            # 保留数据源时间戳，避免旧快照被本次读取时间误标为新鲜。
            snap = str(raw["snapshot"])

        half: list = []  # 判为「只改了百分比」的源页（日志用）

        # 社区快照各段带自己的快照时刻（2026-10-19）；其它通道两段同一时刻
        sect_snap = {
            k: (str(raw["snapshots"][k]) if used_community and raw.get("snapshots") else snap)
            for k in ("tenet", "coda")
        }

        def _since(old_vals, new_items, recorded, legacy, page, fb=None):
            return self._valence_since(
                old_vals,
                new_items,
                recorded,
                legacy,
                revs.get(page),
                fb or snap,
                tenet_data if page == "Tenet Weapons" else coda_data,
                now,
                half,
                page,
            )

        old_t = self.valence_values(tenet_data.get("items"))
        old_t_since = tenet_data.get("valence_values_since")
        old_t_snap = tenet_data.get("valence_snapshot")
        for it in tenet_data.get("items") or []:
            elem, pct = parsed["tenet"][it["en"]]
            it["element"], it["bonus"] = elem, pct
        tenet_data["valence_values_since"] = _since(
            old_t,
            tenet_data.get("items"),
            old_t_since,
            old_t_snap,
            "Tenet Weapons",
            sect_snap["tenet"],
        )
        # ★ A/B 两批都给值（源页两批同页全量）；缺的那批保留原值，不清空
        old_c_since = list(coda_data.get("batch_values_since") or [])
        old_c_since += [None] * (len(batches) - len(old_c_since))
        old_c_snap = coda_data.get("valence_snapshot")
        new_c_since = []
        for idx, b_items in enumerate(batches):
            old_c = self.valence_values(b_items)
            table = parsed["coda"].get(idx + 1) or {}
            for it in b_items:
                if it.get("en") in table:
                    elem, pct = table[it["en"]]
                    it["element"], it["bonus"] = elem, pct
            new_c_since.append(
                _since(
                    old_c, b_items, old_c_since[idx], old_c_snap, "Coda Weapons", sect_snap["coda"]
                )
            )
        coda_data["batch_values_since"] = new_c_since
        tenet_data["valence_snapshot"] = sect_snap["tenet"]
        coda_data["valence_snapshot"] = sect_snap["coda"]
        via = "(wfhelper)" if used_wfhelper else "(community)" if used_community else ""
        if used_wfhelper:
            src = "WFHelper 公开接口（数据同样来自 wiki 玩家上报；后台可选通道）"
        elif used_community:
            src = "community-snapshot（wiki《Reset》数据，由有 FS 的机器发布）"
        else:
            src = "wiki 源页 wikitext（Coda_Weapons / Tenet_Weapons）"
        tenet_data["valence_source"] = src
        coda_data["valence_source"] = src
        self._ensure_open()
        if generation != self._community_generation or (
            used_wfhelper and not self.wfhelper_valence
        ):
            return "no-community"
        paths.atomic_write_text(
            paths.write_path("rotations.json"),
            json.dumps(rot, ensure_ascii=False, indent=1),
            mode=0o644,
        )
        if used_community:
            self._note_comm("valence.json", "adopted", f"批次 {labels[bi]}", snap)
        same = [
            n
            for n, d in (("信条", tenet_data), ("终幕", coda_data))
            if self.valence_values_stale(d, now)
        ]
        if same:
            logger.warning(
                "%s元素加成已换轮，但抓到的数值疑似仍是上一轮（wiki 尚未完整更新%s），"
                "卡面标注疑似上一轮；后台每轮继续重抓",
                "、".join(same),
                "：元素列与上一轮完全相同、只改了百分比" if half else "",
            )
            return f"not-updated {snap} batch={labels[bi]}{via}"
        return f"refreshed {snap} batch={labels[bi]}{via}"
