"""版本、数据账本、后台任务与面板概览。"""

from __future__ import annotations

import asyncio
import math
import re
import time
from pathlib import Path
from typing import Any, Optional

from ..panel_status import (
    INFO,
    OK,
    STALE,
    WARN,
    _data_check_error,
    _fresh_part,
    _load,
    _row,
    freshness,
    registry_rows,
)

from .runtime import (
    COMMAND_ALIASES,
    PLUGIN_VERSION,
    PROFILE,
    _global_disabled_commands,
    data_registry,
    display_time,
    logger,
    paths,
    public_error_text,
    source_status,
)
from .subscriptions import push_state, subscriptions


_LOADED_AT = time.time()  # 插件（本模块）加载时刻：「关于」页的运行时长

PUBLIC_REPO = PROFILE.repository

# 「关于」页的数据来源与许可（与 README「数据来源」一节同口径；只列主要来源）
ABOUT_SOURCES = [
    ("世界状态", "DE 官方 api.warframe.com", "", ["https://api.warframe.com/cdn/worldState.php"]),
    (
        "中文译名 / 紫卡词条模板 / 武器面板",
        "DE 官方 Public Export",
        "",
        ["https://wiki.warframe.com/w/Public_Export"],
    ),
    (
        "紫卡词条正负与限制、武器兼容标签",
        "warframe-public-export-plus",
        "MIT",
        ["https://github.com/calamity-inc/warframe-public-export-plus"],
    ),
    (
        "武器攻击形态 / 灵化形态与进化 / CO 分类 / Archgun 面板 / 回响加成 / 紫卡倾向",
        "英文 wiki（wiki.warframe.com）",
        "CC BY-NC-SA 3.0",
        ["https://wiki.warframe.com/"],
    ),
    (
        "掉落表、武器基础面板",
        "WFCD warframe-drop-data / warframe-items",
        "MIT",
        ["https://github.com/WFCD/warframe-drop-data", "https://github.com/WFCD/warframe-items"],
    ),
    (
        "MOD 等级与逐级数值",
        "DE 官方 Public Export",
        "",
        ["https://wiki.warframe.com/w/Public_Export"],
    ),
    (
        "WFCD 未收录的武器（新武器 / 空战枪 / 守护武器）",
        "英文 wiki + DE 官方 Public Export",
        "CC BY-NC-SA 3.0",
        ["https://wiki.warframe.com/", "https://wiki.warframe.com/w/Public_Export"],
    ),
    ("市场价 / 玄骸拍卖 / 紫卡词条抽样", "warframe.market", "", ["https://warframe.market/"]),
    (
        "MOD 互斥 / 条件叠层 / 不兼容武器",
        "英文 wiki + DE 官方 Public Export + warframe-public-export-plus",
        "CC BY-NC-SA 3.0 / MIT",
        [
            "https://wiki.warframe.com/",
            "https://wiki.warframe.com/w/Public_Export",
            "https://github.com/calamity-inc/warframe-public-export-plus",
        ],
    ),
    (
        "常用敌人",
        "英文 wiki + warframe-public-export-plus",
        "CC BY-NC-SA 3.0 / MIT",
        [
            "https://wiki.warframe.com/",
            "https://github.com/calamity-inc/warframe-public-export-plus",
        ],
    ),
    ("随包字体", "Noto Sans CJK SC 子集", "SIL OFL 1.1", ["https://github.com/notofonts/noto-cjk"]),
    ("插件图标", PROFILE.icon_credit or PROFILE.brand, "", []),
]


def _meta_of(name: str, *keys: str) -> str:
    """随包数据文件 ``_meta`` / 顶层里的某个字段（取不到返回空串）。"""
    try:
        doc = _load(name)
    except Exception:  # noqa: BLE001
        return ""
    for k in keys:
        cur: Any = doc
        for part in k.split("."):
            cur = cur.get(part) if isinstance(cur, dict) else None
        if cur:
            return str(cur)
    return ""


def _astrbot_version() -> str:
    try:
        from astrbot.core.config.default import VERSION  # type: ignore

        return str(VERSION)
    except Exception:  # noqa: BLE001
        return ""


def about_info(now: Optional[float] = None) -> dict:
    """「关于」页：插件 / 运行环境 / 数据版本 / 数据来源与许可。只读、不含路径与主机名。"""
    import platform

    now = time.time() if now is None else now
    ver = PLUGIN_VERSION
    n_cmd = len(COMMAND_ALIASES)
    reg = registry_rows()
    registry_error = next((r["check_error"] for r in reg if "check_error" in r), None)
    counts: dict[str, int] = {}
    for r in reg:
        if "check_error" in r:
            continue
        st = str(r.get("status") or "")
        counts[st] = counts.get(st, 0) + 1
    up = max(0, int(now - _LOADED_AT))
    return {
        "plugin": {
            "name": PROFILE.brand,
            **({"display_names": dict(PROFILE.display_names)} if PROFILE.display_names else {}),
            "version": ver,
            "author": PROFILE.author,
            "license": "GPL-3.0",
            "repo": PUBLIC_REPO,
            "commands": n_cmd,
        },
        "runtime": {
            "python": platform.python_version(),
            "astrbot": _astrbot_version(),
            "uptime_s": up,
        },
        # ★ 2026-10-27（线上实测）：**顶层不能叫 `data`** —— AstrBot 的插件页桥在拿到
        #   响应后执行 `r.data.data ?? r.data`，本键会把整包（plugin / runtime / sources）
        #   挤掉，页面只剩这 5 个字段 ⇒ 关于页全显示「未知 / 空表」。
        #   （P3 首版就踩了，只是当时用桩渲染页面、没走真实桥，没暴露。）
        "data_versions": {
            "damage_wiki_snapshot": _meta_of("weapon_attacks.json", "_meta.wiki_snapshot"),
            "riven_pools_generated": _meta_of("de/riven_pools.json", "_generated_at"),
            "riven_survey_date": _meta_of("de/riven_pools_survey.json", "_surveyed"),
            "registry_total": len(reg) if registry_error is None else None,
            "registry_status": counts,
            "registry_error": registry_error,
        },
        "sources": [
            {"id": source_id, "item": a, "source": b, "license": c, "links": list(u)}
            for source_id, (a, b, c, u) in zip(
                (
                    "worldstate",
                    "translations",
                    "riven_rules",
                    "weapon_mechanics",
                    "drops",
                    "mod_ranks",
                    "extra_weapons",
                    "market",
                    "mod_rules",
                    "enemies",
                    "font",
                    "icon",
                ),
                ABOUT_SOURCES,
                strict=True,
            )
        ],
    }


def ledger_rows(run_dir: Path | None = None) -> list[dict]:
    """有效数据账本（``core/data_registry.ledger``；出错不拖垮整页）。

    逐份对照「运行目录副本 / 随包种子」，说明插件实际读到哪一份；**只读**（不改名 /
    不删除 / 不写任何数据文件）。运行目录未注入（== 包内目录）时 ``ledger()`` 返回 ``[]``。"""
    try:
        return data_registry.ledger(run_dir=run_dir)
    except Exception as exc:  # noqa: BLE001
        error = _data_check_error("data_registry.ledger", exc)
        return [
            {
                "file": "data_registry.ledger",
                "tracked": True,
                "active": "none",
                "verdict": "none",
                "reason_code": "row_unavailable",
                "action_code": "check_logs",
                "run": {"exists": False, "diagnostic": error["reason"]},
                "check_error": error,
            }
        ]


class OverviewRoutes:
    async def about(self):
        if (g := self._gone()) is not None:
            return g
        return about_info()

    def background_rows(self) -> list[dict]:
        """只读任务状态；实际 Task 校正元数据，不将检查成功时间当作数据更新时间。"""
        records = getattr(self.p, "_background_status", {})
        records = records if isinstance(records, dict) else {}
        specs = [
            ("rank", "自动价格榜", self.p, "_auto_task", True),
            ("valence", "轮换检查", self.p, "_valence_task", True),
            ("revision", "文档更新检查", self.p, "_revision_task", True),
            ("community", "社区检查", self.p, "_community_task", True),
            ("boot", "启动预热", self.p, "_boot_task", False),
            ("warmup", "本地预热", self.p, "_warm_task", False),
            ("manual_rank", "手动价格榜", self.p.client, "_rank_crawl_task", False),
            ("manual_riven", "手动紫卡现价", self.p.client, "_riven_rt_crawl_task", False),
            ("font", "字体下载 / 导入", self, "_font_task", False),
        ]

        def epoch(value):
            try:
                value = float(value)
            except (TypeError, ValueError, OverflowError):
                return None
            return value if math.isfinite(value) and value > 0 else None

        def boot_recovery(meta: dict) -> tuple[bool, float | None]:
            """只读检查启动预热中降级的项是否已在当前进程恢复，不修改原始元数据。"""
            checks = meta.get("checks")
            if meta.get("result") != "degraded" or not isinstance(checks, dict) or not checks:
                return False, None
            boot_end = epoch(meta.get("last_finished")) or 0.0
            client = getattr(self.p, "client", None)
            recovered_times = []
            for tag, item in checks.items():
                if isinstance(item, dict) and item.get("result") == "ok":
                    continue
                if tag == "社区快照（元素加成 / 言录使）":
                    times = [
                        ts
                        for name in ("valence", "revision", "community")
                        if isinstance(records.get(name), dict)
                        and records[name].get("result") == "ok"
                        and (ts := epoch(records[name].get("last_success"))) is not None
                        and ts >= boot_end
                    ]
                    if not times:
                        return False, None
                    recovered_times.append(max(times))
                elif tag == "社区静态快照（仲裁评级 / 奸商）":
                    comm_log = getattr(client, "community_log", None)
                    if not isinstance(comm_log, dict):
                        return False, None
                    static_times = []
                    for name in ("arb_ratings.json", "baro_history.json"):
                        ent = comm_log.get(name)
                        ts = epoch(ent.get("checked_at")) if isinstance(ent, dict) else None
                        if (
                            not isinstance(ent, dict)
                            or ent.get("result") not in ("fresh", "adopted")
                            or ts is None
                            or ts < boot_end
                        ):
                            return False, None
                        static_times.append(ts)
                    recovered_times.append(max(static_times))
                elif tag == "WM 物品表":
                    tables = getattr(client, "_wm_item_tables", None)
                    if not (
                        isinstance(tables, dict)
                        and any(
                            isinstance(entry, tuple) and len(entry) >= 2 and bool(entry[1])
                            for entry in tables.values()
                        )
                    ):
                        return False, None
                elif tag == "WM 紫卡武器表":
                    tables = getattr(client, "_riven_tables", None)
                    if not (
                        isinstance(tables, dict)
                        and any(
                            isinstance(entry, tuple) and len(entry) >= 3 and bool(entry[2])
                            for entry in tables.values()
                        )
                    ):
                        return False, None
                else:
                    return False, None
            return True, (max(recovered_times) if recovered_times else boot_end or None)

        rows = []
        for key, label, owner, attr, permanent in specs:
            meta = records.get(key) or {}
            meta = meta if isinstance(meta, dict) else {}
            task = getattr(owner, attr, None)
            task = task if isinstance(task, asyncio.Task) else None
            if key.startswith("manual_") and task is not None:
                # 每次手动任务自己的结果；自动抓取或后续轮次不能改写历史结果。
                current = getattr(task, "_wf_crawl_status", None)
                if isinstance(current, dict):
                    meta = current
            alive = task is not None and not task.done()
            state = str(meta.get("state") or "unknown")
            result = meta.get("result")
            raw_detail = str(meta.get("detail") or "").strip()
            detail = public_error_text(raw_detail)[:240] if raw_detail else ""
            # 元数据可能保存异常消息；概览只展示类型，绝不透出凭据或连接地址。
            error = ""
            if meta.get("last_error"):
                match = re.match(
                    r"^([A-Za-z_]\w*(?:Error|Exception|Timeout))(?::|$)", str(meta["last_error"])
                )
                error = match.group(1) if match else "有异常记录"
            recovered_at = None
            boot_recovered = False
            if key == "boot" and not alive:
                boot_recovered, recovered_at = boot_recovery(meta)
                if boot_recovered:
                    total = len(meta.get("checks") or {})
                    result = "ok"
                    detail = f"{total}/{total} 项检查正常；启动降级项后续已恢复"
                    error = ""
            status = STALE if result == "error" else WARN if result == "degraded" else INFO
            if alive:
                state = "waiting" if state == "waiting" else "running"
                if (
                    getattr(task, "_wf_cancel_requested", False)
                    or getattr(task, "cancelling", lambda: 0)()
                ):
                    state, detail = "running", "正在取消并释放资源"
                if result == "ok":
                    status = OK
            elif task is not None:
                if task.cancelled():
                    state, status = "cancelled", WARN
                else:
                    exc = task.exception()
                    if exc is not None:
                        state, status, error = "failed", STALE, type(exc).__name__
                    elif permanent:
                        state, status, detail = "failed", STALE, "常驻任务已结束"
                    else:
                        state = "failed" if result == "error" else "completed"
                        if result not in ("error", "degraded"):
                            status = OK
            elif key.startswith("manual_") or key == "font":
                state, status = "idle", INFO
            elif permanent and meta:
                state, status, detail = "failed", WARN, "常驻任务未运行"
            elif boot_recovered:
                state, status = "completed", OK
            if key == "font" and task is not None and task.done() and not task.cancelled():
                if self.font_job.get("state") == "failed":
                    state, status, result = "failed", STALE, "error"
                    detail = "下载或导入失败，详情见外观页"
            timestamps = {
                field: epoch(meta.get(field))
                for field in (
                    "last_attempt",
                    "last_started",
                    "last_finished",
                    "last_success",
                    "last_error_at",
                )
            }
            if boot_recovered:
                if timestamps["last_success"] is None:
                    timestamps["last_success"] = recovered_at
                timestamps["last_error_at"] = None
            rows.append(
                {
                    "key": key,
                    "label": label,
                    "alive": alive,
                    "state": state,
                    "status": status,
                    "result": result,
                    "detail": detail,
                    "last_error": error,
                    **timestamps,
                    "next_run": epoch(meta.get("next_run")) if alive else None,
                }
            )
        return rows

    async def overview(self):
        if (g := self._gone()) is not None:
            return g
        reveal = self._query("reveal", "0") == "1"
        return await self._overview_snapshot(reveal)

    @staticmethod
    def _overview_disk(run_dir: Path) -> dict:
        try:
            fresh = freshness(run_dir=run_dir)
        except (AttributeError, TypeError, ValueError, LookupError, ArithmeticError) as exc:
            # 各文件通常由 freshness 逐行诊断；汇总自身出错时仍须读取独立账本。
            logger.warning("总览新鲜度汇总失败（%s）", type(exc).__name__)
            fresh = [
                _row(
                    "数据新鲜度",
                    WARN,
                    "",
                    [
                        _fresh_part(
                            "overview_unavailable",
                            "overview.freshness 结构异常，请查看有效数据账本",
                        )
                    ],
                )
            ]
        registry, ledger = registry_rows(run_dir), ledger_rows(run_dir)
        return {
            "freshness": fresh,
            "registry": registry,
            "registry_error": next(
                (r["check_error"] for r in registry if "check_error" in r), None
            ),
            "ledger": ledger,
            "ledger_error": next((r["check_error"] for r in ledger if "check_error" in r), None),
        }

    async def _overview_snapshot(self, reveal: bool):
        run_dir = paths.run_dir()
        task = self._overview_scans.get(run_dir)
        if task is None:
            task = asyncio.create_task(asyncio.to_thread(self._overview_disk, run_dir))
            self._overview_scans[run_dir] = task

            def finished(done):
                self._overview_scans.pop(run_dir, None)
                if not done.cancelled():
                    done.exception()

            task.add_done_callback(finished)
        disk = await asyncio.shield(task)
        if (g := self._gone()) is not None:
            return g
        ver = PLUGIN_VERSION
        payload = {
            "version": ver,
            "now": time.time(),
            "display_timezone": display_time.panel_timezone(
                (getattr(self.p, "cfg", None) or {}).get("display_timezone")
            ),
            "background": self.background_rows(),
            "source_status": source_status.summary(self.p.client),
            **disk,
            "disabled_commands": sorted(_global_disabled_commands(getattr(self.p, "cfg", None))),
            "push": push_state(self.p.push),
            "subs": subscriptions(
                self.p.subs, getattr(self.p, "groups", None), reveal=reveal, plugin=self.p
            ),
            "flare_enabled": bool(getattr(self.p.client, "flare_enabled", False)),
            # 社区快照采用记录（批次 B 全链路健康记录·插件侧）：这台机器最近一次检查每份快照的结论
            "community": (
                self.p.client.community_report()
                if hasattr(self.p.client, "community_report")
                else []
            ),
            "community_base": str(getattr(self.p.client, "community_base", "") or ""),
        }
        return payload
