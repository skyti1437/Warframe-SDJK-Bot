"""社区快照、首启预热、修订检查与每六小时复核。"""

from __future__ import annotations

import asyncio
import random
import time
from pathlib import Path

from .runtime import logger, TaskState


def _log_process_memory():
    """可选的 Linux 内存观测不能阻断数据检查。"""
    try:
        rows = Path("/proc/self/status").read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return
    values = []
    for row in rows:
        if row.startswith(("VmRSS:", "VmSwap:")):
            key, value = row.split(":", 1)
            values.append(f"{key}={value.strip()}")
    if values:
        logger.info("进程内存自报：%s", " ".join(values))


async def _refresh_weekly_shops(client) -> dict:
    """保留每个商店的回退提示。逐项处理异常，取消信号直接向外传播。"""
    outcomes = {}
    for label, method, pending, failed in (
        (
            "言录使",
            "refresh_acrichis_week",
            "言录使货单待获取或更新，wiki 当期上报尚未更新；保留已有缓存，卡面暂以候选池展示",
            "言录使本周货单自动抓取失败：保留已有运行缓存，后台下轮自动重试；缺值卡面展示待获取与候选池",
        ),
        (
            "娜塔喀萨",
            "refresh_natahgasa_week",
            "娜塔喀萨货单待更新，本周尚未获取到新货单；保留已有缓存并标明上期",
            "娜塔喀萨本周货单自动刷新失败：保留已有运行缓存，下轮自动重试",
        ),
    ):
        fetch = getattr(client, method, None)
        if not callable(fetch):
            continue
        try:
            result = await fetch()
        except Exception as exc:
            logger.warning("%s本周货单自动刷新异常：%s", label, type(exc).__name__)
            outcomes[label] = "failed"
            continue
        outcomes[label] = result
        if result == "refreshed":
            logger.info("%s本周货单已自动刷新", label)
        elif result == "not-updated":
            logger.warning(pending)
        elif result == "failed":
            logger.warning(failed)
    return outcomes


class SnapshotTasks(TaskState):
    async def _flare_phase(self) -> str:
        """wiki 类刷新的前置判定：``off`` / ``absent`` / ``ready``。

        ★ 这是「告警分级」的唯一入口（v1.0.8，issue #1 实测）：三态分别对应
        「不尝试也不告警 / 降频提示一次 / 正常刷新（失败即真故障，照旧 WARN）」。
        探测本身异常按 ``absent`` 处理（保守：宁可少打扰，也不误报故障）。
        """
        if not self.client.flare_enabled:
            return "off"
        try:
            if await self.client.flare_reachable():
                return "ready"
        except Exception:  # noqa: BLE001 - 探测异常按不可达处理
            return "absent"
        return "absent"

    def _warn_flare_absent_once(self) -> None:
        """「没部署 FlareSolverr」的**降频**提示（24h 一次；v1.0.8，issue #1 实测）。

        与真故障分开：FS **可达但求解失败**仍每轮 WARN（不把真问题静默）；
        FS **压根不可达**（没部署/地址不对）只提示一次并给出两条处置路径，
        不再每小时打扰不用这个可选组件的用户。
        """
        now = time.time()
        if now - getattr(self, "_flare_absent_warned_at", 0.0) < 24 * 3600:
            return
        self._flare_absent_warned_at = now
        logger.warning(
            "未检测到可用的 FlareSolverr（可选组件）：wiki 类快照"
            "（信条/终幕元素加成、言录使货单）将使用**社区快照或已有运行缓存**，缺值时等待后台获取"
            "（社区快照来自公开仓 bot-data 分支，免盾，有就自动用）；仍会尝试普通 HTTP 获取 wiki。"
            "· 不需要该功能：在配置面板关闭「启用 CF 绕过代理（FlareSolverr）」，本提示随之消失；"
            "· 需要：部署 FlareSolverr 并把可达地址填进「FlareSolverr 地址」"
            "（容器内 127.0.0.1 到不了宿主机，常用 http://172.17.0.1:8191）。"
        )

    _BOOT_CHECK_COMMUNITY = "社区快照（元素加成 / 言录使）"
    _BOOT_CHECK_STATIC = "社区静态快照（仲裁评级 / 奸商）"
    _BOOT_CHECK_WM_ITEMS = "WM 物品表"
    _BOOT_CHECK_WM_RIVEN = "WM 紫卡武器表"

    def _reconcile_boot_recovery(self, *tags: str, now: float | None = None) -> bool:
        """后续定时或手动刷新把启动降级项补齐后，自动收敛 boot 行的降级标记。"""
        if not tags:
            return False
        records = getattr(self, "_background_status", None)
        if not isinstance(records, dict):
            return False
        boot = records.get("boot")
        if not isinstance(boot, dict) or boot.get("result") != "degraded":
            return False
        checks = boot.get("checks")
        if not isinstance(checks, dict) or not checks:
            return False
        updated = False
        new_checks = {k: (dict(v) if isinstance(v, dict) else v) for k, v in checks.items()}
        for tag in tags:
            item = new_checks.get(tag)
            if isinstance(item, dict) and item.get("result") != "ok":
                item["result"] = "ok"
                item["detail"] = "后续已恢复"
                updated = True
        if not updated:
            return False
        total = len(new_checks)
        ok = sum(
            1
            for item in new_checks.values()
            if isinstance(item, dict) and item.get("result") == "ok"
        )
        row = dict(boot)
        row["checks"] = new_checks
        if ok == total:
            ts = time.time() if now is None else now
            row["result"] = "ok"
            row["state"] = "completed"
            row["detail"] = f"{ok}/{total} 项检查正常；启动降级项后续已恢复"
            row["last_success"] = ts
            row.pop("last_error", None)
            row.pop("last_error_at", None)
        else:
            row["detail"] = f"{ok}/{total} 项检查正常；实际采用情况见数据页"
        records["boot"] = row
        return True

    async def _boot_warm(self, *, include_community: bool = True) -> None:
        """后台预热社区快照、WM 物品与紫卡武器表。

        数据未过期时跳过相应请求。预热可避免首次查询下载数据或访问冷缓存。
        各项单独限时，失败时记录异常类型。
        """
        # 隔离各项异常和超时，保证前一项失败时后续项目仍有机会预热。
        SnapshotTasks._note_background(self, "boot", "running")
        ok, wm_ok, checks = 0, 0, {}
        jobs = (
            (SnapshotTasks._BOOT_CHECK_COMMUNITY, self._refresh_from_community, 90),
            (SnapshotTasks._BOOT_CHECK_STATIC, self._refresh_static_community, 90),
            (SnapshotTasks._BOOT_CHECK_WM_ITEMS, self.client.wm_items, 120),
            (SnapshotTasks._BOOT_CHECK_WM_RIVEN, self.client.wm_riven_weapons, 120),
        )
        # 轻量模式由界面自己的同步任务负责社区快照，避免同一批数据重复取数。
        if not include_community:
            jobs = jobs[2:]
        for tag, make, limit in jobs:
            started = time.perf_counter()
            try:
                result = await asyncio.wait_for(make(), timeout=limit)
                outcome, detail = SnapshotTasks._refresh_outcome(result)
                if tag.startswith("WM") and not result:
                    outcome, detail = "degraded", "物品表为空"
                if outcome == "ok":
                    ok += 1
                    wm_ok += tag.startswith("WM")
            except asyncio.CancelledError:
                SnapshotTasks._note_background(self, "boot", "cancelled")
                raise
            except Exception as exc:  # noqa: BLE001 - 单项失败不连累其它预热
                outcome, detail = "error", type(exc).__name__
                logger.warning("首启预热「%s」跳过/失败：%s", tag, type(exc).__name__)
            checks[tag] = {
                "result": outcome,
                "detail": detail,
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
            }
        if wm_ok == 2:
            logger.info("首启预热：WM 物品/紫卡武器表已就绪")
        logger.info("首启预热完成 %d/%d 项", ok, len(jobs))
        SnapshotTasks._note_background(
            self,
            "boot",
            "ok" if ok == len(jobs) else "degraded",
            f"{ok}/{len(jobs)} 项检查正常；实际采用情况见数据页",
        )
        self._background_status["boot"] = {**self._background_status["boot"], "checks": checks}

    async def _refresh_static_community(self) -> dict:
        """静态快照（仲裁评级 / 奸商到访历史）从 bot-data 拉新；与有没有 FS 无关。"""
        try:
            res = await self.client.refresh_community_static()
        except Exception as exc:  # noqa: BLE001
            logger.debug("社区静态快照不可用：%s", type(exc).__name__)
            return {"社区静态": "failed"}
        for name, st in res.items():
            if st.startswith("refreshed"):
                logger.info("%s 已从社区快照更新：%s", name, st)
            elif st.startswith("invalid"):
                logger.warning("社区快照 %s 校验不过，未采用：%s", name, st)
        return res

    async def _refresh_from_community(self) -> dict:
        """仅请求社区快照。每个来源单独记状态，单项失败继续检查下一项。"""
        results = {}
        tasks = [
            ("元素加成", lambda: self.client.refresh_valence(community_only=True)),
            ("言录使货单", lambda: self.client.refresh_acrichis_week(community_only=True)),
        ]
        nata_fn = getattr(self.client, "refresh_natahgasa_week", None)
        if callable(nata_fn):
            tasks.append(("娜塔喀萨货单", lambda: nata_fn(community_only=True)))
        for tag, make in tasks:
            try:
                st = await make()
            except Exception as exc:  # noqa: BLE001
                logger.debug("社区快照（%s）不可用：%s", tag, type(exc).__name__)
                results[tag] = "failed"
                continue
            results[tag] = st
            if isinstance(st, str) and st.startswith("refreshed"):
                logger.info("%s已从社区快照刷新：%s", tag, st)
        return results

    @staticmethod
    def _secs_to_aligned_tick(step_hours: int = 6, minute: int = 5, jitter_min: int = 15) -> float:
        """距下一个「整 step 小时 + minute 分」UTC 边界的秒数（含随机抖动）。

        ★ 2026-09-25：旧写法是 ``sleep(6*3600)``，检查点跟着**开机时刻**漂；
        而换轮全在 **00:00 UTC**（效价每 4 天、言录使每周）—— 最坏要等 6h 才
        发现新轮次，社区快照（给没装 FS 的用户）也就跟着晚。对齐到 ``XX:05``
        后在对应检查点刷新；抖动 0–15 分钟避免所有实例在同一分钟扎堆打 wiki。
        """
        from datetime import datetime, timedelta, timezone

        now = datetime.now(timezone.utc)
        nxt = now.replace(minute=0, second=0, microsecond=0)
        nxt -= timedelta(hours=nxt.hour % step_hours)
        nxt += timedelta(minutes=minute)
        if nxt <= now:
            nxt += timedelta(hours=step_hours)
        nxt += timedelta(minutes=random.randint(0, jitter_min))
        return max(60.0, (nxt - now).total_seconds())

    async def _community_autoloop(self):
        """每 30 分钟检查社区快照，本地仍新鲜时由业务入口直接短路。

        与源页检查独立：HTTP/浏览器不可用时也能更新；FS 开关不控制该任务。
        """
        n = 0
        while True:
            try:
                client = getattr(self, "client", None)
                if getattr(client, "reference_tables", None) is not None:
                    await client.warm_reference_tables(market=n > 0)
                await self._background_sleep("community", 30 * 60)
                self._note_background("community", "running")
                n += 1
                results = {}
                recovered = []
                if n % 6 == 0:
                    static_res = await self._refresh_static_community()
                    results.update(static_res)
                    if self._refresh_outcome(static_res)[0] == "ok":
                        recovered.append(SnapshotTasks._BOOT_CHECK_STATIC)
                comm_res = await self._refresh_from_community()
                results.update(comm_res)
                if self._refresh_outcome(comm_res)[0] == "ok":
                    recovered.append(SnapshotTasks._BOOT_CHECK_COMMUNITY)
                state, detail = self._refresh_outcome(results)
                self._note_background("community", state, detail)
                reconcile = getattr(self, "_reconcile_boot_recovery", None)
                if recovered and callable(reconcile):
                    reconcile(*recovered)
            except asyncio.CancelledError:
                self._note_background("community", "cancelled")
                raise
            except Exception as exc:  # noqa: BLE001 - 轻轮询失败只记状态，不打扰群聊
                self._note_background("community", "error", type(exc).__name__)
                await self._background_sleep("community", 60)

    async def _revision_autoloop(self):
        """轮询文档修订，取固定正文比较业务内容；原六小时刷新仍独立兜底。"""
        delay = random.uniform(60, 120)
        failures = 0
        labels = {"tenet": "信条", "coda": "终幕", "acrithis": "言录使"}
        while True:
            try:
                # 首轮稍后执行，避免与启动预热同时争用源页；重载后仍会恢复观测。
                await self._background_sleep("revision", delay)
                if getattr(self.client, "_closing", False):
                    raise asyncio.CancelledError
                self._note_background("revision", "running")
                result = await asyncio.wait_for(self.client.check_rotation_revisions(), timeout=300)
                allowed = {"fresh", "unchanged", "refreshed", "not-updated", "failed"}
                if (
                    not isinstance(result, dict)
                    or set(result) != set(labels)
                    or any(value not in allowed for value in result.values())
                ):
                    raise ValueError("文档修订检查返回了不完整的结果")
                failed = [labels[key] for key, value in result.items() if value == "failed"]
                pending = [labels[key] for key, value in result.items() if value == "not-updated"]
                changed = [labels[key] for key, value in result.items() if value == "refreshed"]
                if failed:
                    failures += 1
                    state, detail = "degraded", "修订检查失败：" + "、".join(failed)
                elif pending:
                    failures = 0
                    state, detail = "degraded", "尚无可采用的本轮内容：" + "、".join(pending)
                else:
                    failures = 0
                    state = "ok"
                    detail = "文档修订已检查" if changed else "文档修订已检查，未发现内容变化"
                if changed:
                    detail += "；已更新：" + "、".join(changed)
                    logger.info("文档修订驱动已更新：%s", "、".join(changed))
                self._note_background("revision", state, detail)
                reconcile = getattr(self, "_reconcile_boot_recovery", None)
                if state == "ok" and callable(reconcile):
                    reconcile(SnapshotTasks._BOOT_CHECK_COMMUNITY)
            except asyncio.CancelledError:
                self._note_background("revision", "cancelled")
                raise
            except Exception as exc:  # noqa: BLE001 - 新检查失败不影响原定时兜底
                failures += 1
                self._note_background("revision", "error", type(exc).__name__)
                logger.warning("文档修订检查失败，将退避重试：%s", type(exc).__name__)
            delay = (min(3600, 15 * 60 * 2 ** min(failures, 2))) + random.uniform(0, 120)

    async def _valence_autoloop(self):
        """插件内置定时：每 6 小时检查一轮 wiki 类快照。

        信条/终幕元素加成与言录使货单先尝试普通 HTTP；遇到拦截后，
        按配置使用 FlareSolverr，再由业务入口回退社区快照。
        关闭浏览器代理不关闭源页刷新；失败仍按一小时退避，成功按六小时对齐。
        """
        while True:
            try:
                self._note_background("valence", "running")
                _log_process_memory()

                # 传输入口先直连，再按配置决定是否启用浏览器；不以前置探活挡住直连。
                try:
                    status = await self.client.refresh_valence()
                except Exception:
                    # 其余货单仍有各自的来源。保留效价异常，沿用外层错误回执和一小时退避。
                    await _refresh_weekly_shops(self.client)
                    raise
                if status != "fresh":
                    logger.info("元素加成快照已刷新：%s", status)
                outcome_map = {"效价": status, **await _refresh_weekly_shops(self.client)}
                state, detail = self._refresh_outcome(outcome_map)
                self._note_background("valence", state, detail)
                reconcile = getattr(self, "_reconcile_boot_recovery", None)
                if state == "ok" and callable(reconcile):
                    reconcile(SnapshotTasks._BOOT_CHECK_COMMUNITY)
                await self._background_sleep("valence", self._secs_to_aligned_tick())
            except asyncio.CancelledError:
                self._note_background("valence", "cancelled")
                raise
            except Exception as e:  # noqa: BLE001
                logger.warning("元素加成快照刷新失败（1 小时后重试）：%s", type(e).__name__)
                self._note_background("valence", "error", type(e).__name__)
                await self._background_sleep("valence", 3600)
