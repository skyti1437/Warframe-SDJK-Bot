"""快照刷新、数据源连通性与冷却。"""

from __future__ import annotations

import copy
import time
from urllib.parse import urlsplit

from ..panel_status import freshness

from .operations import _PanelClosed, _panel_diagnostic, _panel_error
from .runtime import (
    RIVEN_RT_MANUAL_COOLDOWN,
    WarframeAPIError,
    logger,
    parse_de_worldstate_urls,
    public_error_text,
    refresh_receipt,
)
from .vision import _VISION_CALL_AUDIT, _VISION_ROUTES


_DATA_TEST_TTL = 30


class SourceRoutes:
    async def refresh(self):
        """从公开仓 bot-data 拉社区快照（效价 + 言录使货单）。只在本地已过期时才会写盘。"""
        if (g := self._gone()) is not None:
            return g
        if self._refresh_lock.locked():
            return _panel_error(
                "refresh_busy",
                "上一次刷新还没结束",
                status=None,
                message_key="error.refresh.refresh_busy",
                ok=False,
            )
        out, receipts = {}, {}
        async with self._refresh_lock:
            refresh_targets = [
                ("valence", self.p.client.refresh_valence),
                ("acrithis", self.p.client.refresh_acrichis_week),
            ]
            nata_fn = getattr(self.p.client, "refresh_natahgasa_week", None)
            if callable(nata_fn):
                refresh_targets.append(("natahgasa", nata_fn))
            for key, fn in refresh_targets:
                try:
                    out[key] = str(await self._wait_for_operation(fn(community_only=True), 60))
                    receipts[key] = refresh_receipt(out[key])
                except _PanelClosed:
                    return self._gone()
                except Exception as exc:  # noqa: BLE001
                    out[key] = f"失败：{_panel_diagnostic(exc)}"
                    receipts[key] = {
                        "status": "failed",
                        "code": "refresh.failed",
                        "params": {},
                        "diagnostic": _panel_diagnostic(exc),
                    }
                if self.closed:
                    return self._gone()
            static = getattr(self.p.client, "refresh_community_static", None)
            if static is not None:
                try:
                    out["static"] = await self._wait_for_operation(static(), 90)
                    receipts["static"] = {
                        key: refresh_receipt(value) for key, value in out["static"].items()
                    }
                except _PanelClosed:
                    return self._gone()
                except Exception as exc:  # noqa: BLE001
                    out["static"] = {"*": f"失败：{_panel_diagnostic(exc)}"}
                    receipts["static"] = {
                        "*": {
                            "status": "failed",
                            "code": "refresh.failed",
                            "params": {},
                            "diagnostic": _panel_diagnostic(exc),
                        }
                    }
        reconcile = getattr(self.p, "_reconcile_boot_recovery", None)
        if callable(reconcile):

            def _good_refresh(val) -> bool:
                text = str(val)
                return text == "fresh" or text.startswith("refreshed")

            recovered = []
            if _good_refresh(out.get("valence", "")) and _good_refresh(out.get("acrithis", "")):
                recovered.append("社区快照（元素加成 / 言录使）")
            static_out = out.get("static")
            if (
                isinstance(static_out, dict)
                and static_out
                and all(_good_refresh(v) for v in static_out.values())
            ):
                recovered.append("社区静态快照（仲裁评级 / 奸商）")
            if recovered:
                reconcile(*recovered)
        logger.info("面板手动刷新快照：%s", out)
        return {"results": out, "receipts": receipts, "freshness": freshness()}

    async def pull(self):
        """从源头重抓（2026-10-18 维护者定：不能只靠定时）：不管本地新不新鲜，立即从 wiki 源页重抓
        元素加成、言录使货单。校验照旧（数值未更新 / 货单目录），校验不过不落盘；
        源页抓不到时各自按原兜底链回落。"""
        if (g := self._gone()) is not None:
            return g
        if self._refresh_lock.locked():
            return _panel_error(
                "refresh_busy",
                "上一次刷新还没结束",
                status=None,
                message_key="error.refresh.refresh_busy",
                ok=False,
            )
        c = self.p.client
        out, receipts = {}, {}
        async with self._refresh_lock:
            pull_targets = [
                ("valence", lambda: c.refresh_valence(force=True)),
                ("acrithis", lambda: c.refresh_acrichis_week(force=True)),
            ]
            nata_fn = getattr(c, "refresh_natahgasa_week", None)
            if callable(nata_fn):
                pull_targets.append(("natahgasa", lambda: nata_fn(force=True)))
            for key, fn in pull_targets:
                try:
                    out[key] = str(await self._wait_for_operation(fn(), 150))
                    receipts[key] = refresh_receipt(out[key], pulled=True)
                except _PanelClosed:
                    return self._gone()
                except Exception as exc:  # noqa: BLE001
                    out[key] = f"失败：{_panel_diagnostic(exc)}"
                    receipts[key] = {
                        "status": "failed",
                        "code": "refresh.failed",
                        "params": {},
                        "diagnostic": _panel_diagnostic(exc),
                    }
                if self.closed:
                    return self._gone()
        reconcile = getattr(self.p, "_reconcile_boot_recovery", None)
        if callable(reconcile):
            if all(
                str(out.get(k, "")) == "fresh" or str(out.get(k, "")).startswith("refreshed")
                for k in ("valence", "acrithis")
            ):
                reconcile("社区快照（元素加成 / 言录使）")
        logger.info("面板从源头重抓：%s", out)
        return {"results": out, "receipts": receipts, "freshness": freshness()}

    async def crawl(self):
        """立即抓排行（2026-10-24 维护者定：加面板按钮）：``target`` = ``riven_rt``（紫卡实时排行）/
        ``wm_ranks``（WM 价格排行）。只负责在后台启动，不等抓完；进度看新鲜度表。
        与群里的「紫卡排行 刷新」/「排行 刷新」同一入口，已在抓时不会重复启动；
        启动和结束后的保护冷却同样适用于面板。"""
        if (g := self._gone()) is not None:
            return g
        body = await self._body()
        if (g := self._gone()) is not None:
            return g
        target = str(body.get("target") or "")
        c = self.p.client
        try:
            if target == "riven_rt":
                state, done, total = c.start_riven_rt_crawl(force=False)
                if state == "cooldown":
                    return _panel_error(
                        "crawl.cooldown",
                        "紫卡 WM 现价抓取仍在保护冷却中，请稍后再试",
                        params={"seconds": RIVEN_RT_MANUAL_COOLDOWN},
                    )
            elif target == "wm_ranks":
                started, done, total = c.start_rank_crawl()
                state = "started" if started else "running"
            else:
                return _panel_error(
                    "crawl.invalid_target", f"未知排行：{target}", params={"target": target}
                )
        except WarframeAPIError as exc:
            return _panel_error(
                "crawl.failed", public_error_text(exc), diagnostic=_panel_diagnostic(exc)
            )
        logger.info("面板立即抓排行 %s：%s（%s/%s）", target, state, done, total)
        return {
            "target": target,
            "state": state,
            "done": done,
            "total": total,
            "freshness": freshness(),
        }

    async def conntest(self):
        if (g := self._gone()) is not None:
            return g
        body = await self._body()
        if (g := self._gone()) is not None:
            return g
        target = str(body.get("target") or "")
        if target not in (
            "flare",
            "vision",
            "vision_routes",
            "vision_live",
            "worldstate",
            "community",
            "wiki",
            "market",
            "riven_market",
        ):
            return _panel_error(
                "connection.invalid_target", f"未知测试项：{target}", params={"target": target}
            )
        route = body.get("route")
        if route is None or route == "":
            route = "compat"
        if target == "vision_live" and (not isinstance(route, str) or route not in _VISION_ROUTES):
            return _panel_error(
                "connection.invalid_route",
                "未知视觉任务：请选择 compat / riven / line / scan",
                route=None,
                attempted=0,
                sent=False,
                not_sent_reason="invalid_route",
                **_VISION_CALL_AUDIT,
            )
        if target in ("vision", "vision_routes"):
            t0 = time.perf_counter()
            res = (
                self._test_vision_routes()
                if target == "vision_routes"
                else self._test_vision_resolve()
            )
            return {**res, "ms": int((time.perf_counter() - t0) * 1000), "target": target}
        if self._test_lock.locked():
            result = _panel_error("connection.busy", "上一项测试还没结束")
            if target == "vision_live":
                result.update(
                    route=route,
                    attempted=0,
                    sent=False,
                    not_sent_reason="test_busy",
                    **_VISION_CALL_AUDIT,
                )
            return result
        async with self._test_lock:
            if (g := self._gone()) is not None:
                return g
            if target in ("worldstate", "community", "wiki", "market", "riven_market"):
                return await self._test_data_source(target)
            t0 = time.perf_counter()
            if target == "flare":
                res = await self._test_flare()
                if self.closed:
                    return self._gone()
            else:
                res = await self._test_vision_live(route)
            res["ms"] = int((time.perf_counter() - t0) * 1000)
            res["target"] = target
            return res

    def _data_test_key(self) -> tuple:
        client = self.p.client
        http = getattr(client, "http", None)
        cfg = getattr(self.p, "cfg", {})
        return (
            id(client),
            id(http),
            str(getattr(http, "timeout", "")),
            tuple(getattr(http, "headers", {}).items()),
            cfg.get("default_platform", "pc"),
            getattr(client, "worldsource", "de"),
            getattr(client, "de_prefer_ipv6", False),
            cfg.get("worldsource", "de"),
            self._running_de_urls(),
            tuple(parse_de_worldstate_urls(cfg["de_worldstate_url"]))
            if "de_worldstate_url" in cfg
            else None,
            getattr(client, "worldstate_base", ""),
            getattr(client, "community_base", ""),
            getattr(client, "allow_private_urls", False),
            getattr(client, "wm_v2_base", ""),
            getattr(client, "flare_enabled", False),
            tuple(getattr(client, "_flare_urls", ())),
            cfg.get("riven_market_enabled") is True,
        )

    def _running_de_urls(self) -> tuple[str, ...]:
        client = self.p.client
        candidates = getattr(client, "_de_worldstate_urls", None)
        if candidates is not None:
            return tuple(candidates())
        return tuple(parse_de_worldstate_urls(getattr(client, "de_worldstate_url", "")))

    async def _test_data_source(self, target: str) -> dict:
        key = self._data_test_key()
        hit = self._data_test_cache.get(target)
        if hit is not None and self._monotonic() < hit[0] and key == hit[1]:
            return {**copy.deepcopy(hit[2]), "cached": True}
        started = time.perf_counter()
        cfg = getattr(self.p, "cfg", {})
        # 按保存的来源和地址测，重载前仍保留运行中的配置。
        saved_ws = cfg.get("worldsource", "de")
        running_ws = getattr(self.p.client, "worldsource", "de")
        saved_de_url = cfg.get("de_worldstate_url")
        probe_options = {}
        pending_de_urls = False
        if target == "worldstate":
            probe_options["worldsource"] = saved_ws
            if saved_ws == "de" and saved_de_url is not None:
                probe_options["de_worldstate_url"] = saved_de_url
                pending_de_urls = (
                    tuple(parse_de_worldstate_urls(saved_de_url)) != self._running_de_urls()
                )
        elif target == "riven_market":
            probe_options["riven_market_enabled"] = cfg.get("riven_market_enabled") is True
        try:
            result = await self._wait_for_operation(
                self.p.client.probe_data_source(
                    target,
                    platform=cfg.get("default_platform", "pc"),
                    **probe_options,
                )
            )
        except _PanelClosed:
            return self._gone()
        except Exception as exc:  # noqa: BLE001 - 原异常可能包含凭据与主机路径
            result = {
                "ok": False,
                "code": "connection.probe_failed",
                "params": {},
                "diagnostic": type(exc).__name__,
                "detail": f"探测失败（{type(exc).__name__}），请稍后重试",
                "attempts": [],
                "skipped_reason": "",
            }
        if (g := self._gone()) is not None:
            return g
        if target == "worldstate" and saved_ws != running_ws:
            names = {"de": "DE 世界状态", "warframestat": "warframestat.us"}
            result = {
                **result,
                "reload_notice": {
                    "code": "worldsource",
                    "params": {"saved": saved_ws, "running": running_ws},
                },
                "probe_detail": result.get("detail"),
                "detail": (
                    f"{result.get('detail') or ''}（按设置测的是 {names.get(saved_ws, saved_ws)}；"
                    f"该项需重载插件才生效，当前运行中仍是 {names.get(running_ws, running_ws)}）"
                ),
            }
        elif pending_de_urls:
            result = {
                **result,
                "reload_notice": {"code": "de_urls", "params": {}},
                "probe_detail": result.get("detail"),
                "detail": f"{result.get('detail') or ''}（已按保存的 DE 地址探测，需重载插件后生效）",
            }
        result = {
            **result,
            "target": target,
            "checked_at": time.time() if result.get("attempts") else None,
            "ms": int((time.perf_counter() - started) * 1000),
            "cached": False,
        }
        # 未执行的额度检查不占30秒缓存，额度恢复后可立即重测。
        if not result.get("skipped_reason") and key == self._data_test_key():
            self._data_test_cache[target] = (
                self._monotonic() + _DATA_TEST_TTL,
                key,
                copy.deepcopy(result),
            )
            self._expire_caches()
        return result

    async def _test_flare(self) -> dict:
        c = self.p.client
        if not getattr(c, "flare_enabled", False):
            return {
                "ok": False,
                "code": "connection.flare_disabled",
                "params": {},
                "detail": "配置里已关闭 FlareSolverr（flaresolverr_enabled）",
                "skipped_reason": "disabled",
            }
        try:
            ok = await self._wait_for_operation(c.flare_reachable(timeout=6.0))
        except _PanelClosed:
            return self._gone()
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "code": "connection.probe_failed",
                "params": {},
                "detail": "探测失败，请稍后重试",
                "diagnostic": _panel_diagnostic(exc),
            }

        def endpoint(raw):
            try:
                parts = urlsplit(raw)
                if parts.scheme not in ("http", "https") or not parts.hostname:
                    return ""
                host = parts.hostname
                if ":" in host:
                    host = f"[{host}]"
                port = f":{parts.port}" if parts.port else ""
                return f"{parts.scheme}://{host}{port}" + ("/v1" if parts.path == "/v1" else "")
            except (TypeError, ValueError):
                return ""

        url = endpoint(getattr(c, "_flare_url", ""))
        if ok:
            return {
                "ok": True,
                "code": "connection.flare_connected",
                "params": {"url": url},
                "detail": f"可连：{url}",
            }
        urls = [label for raw in getattr(c, "_flare_urls", []) or [] if (label := endpoint(raw))]
        tried = "、".join(urls)
        return {
            "ok": False,
            "code": "connection.flare_unreachable",
            "params": {"urls": urls},
            "detail": f"候选地址都连不上：{tried or '（无）'}",
        }
