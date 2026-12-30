"""公开社区快照的通道选择、内容校验、回退和诊断。"""

from __future__ import annotations

import json
import time
from typing import Callable, Optional

from .. import paths
from ..logging_compat import logger
from ..rotation_refresh import FILES as ROTATION_FILES
from ..rotation_snapshots import natahgasa_items_ok, parse_community_valence

from .endpoints import (
    COMMUNITY_BUDGET,
    COMMUNITY_COOLDOWN,
    COMMUNITY_FILES,
    COMMUNITY_PER_CHANNEL,
    COMMUNITY_STATIC,
    COMMUNITY_STATIC_SCHEMA,
    COMMUNITY_VALENCE_API_URL,
    _ORACLE_HEADERS,
    community_static_urls,
)
from .errors import (
    WarframeAPIError,
    _CommunityContentError,
    _CommunitySnapshotRejected,
    _JSONResponseRejected,
    _SourceURLRejected,
)
from .http import _wait_with_timeout
from .network import httpx


def _stamp_dt(v):
    """时间戳字段 → aware datetime（ISO 串或 YYYY-MM-DD；不认识返回 None）。"""
    from datetime import datetime, timezone

    try:
        d = datetime.fromisoformat(str(v).strip())
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


_COMMUNITY_STATIC_DETAILS = {
    "snapshot_not_object": "不是 JSON 对象",
    "snapshot_unknown": "未知快照",
    "snapshot_schema_invalid": "schema 不是正整数：{schema!r}",
    "snapshot_schema_newer": "schema {version} 高于本端支持的 {maximum}",
    "snapshot_stamp_missing": "缺时间戳 {field}",
    "snapshot_stamp_future": "时间戳在未来：{timestamp}",
    "snapshot_nodes_short": "节点太少",
    "snapshot_sample_missing": "节点缺样本数 n",
    "snapshot_tier_invalid": "档位取值不认识",
    "snapshot_visits_short": "到访记录太少",
    "snapshot_items_short": "物品太少",
}


def community_static_ok(name: str, d) -> tuple[bool, str]:
    """静态快照的结构校验（纯函数，离线可测）。不过就不采用。"""
    issue = community_static_issue(name, d)
    return (False, issue[1]) if issue else (True, "")


def _community_static_detail(code: str, **params) -> tuple[str, str, dict]:
    return code, _COMMUNITY_STATIC_DETAILS[code].format(**params), params


def community_static_issue(name: str, d) -> tuple[str, str, dict] | None:
    """返回结构故障的键、兼容文案和本地化参数。"""
    if not isinstance(d, dict):
        return _community_static_detail("snapshot_not_object")
    spec = COMMUNITY_STATIC.get(name)
    if spec is None:
        return _community_static_detail("snapshot_unknown")
    # 与发布端 static_ok 使用同一结构版本规则：缺省按 1 处理，拒收未知的更高版本。
    _ver = d.get("schema", COMMUNITY_STATIC_SCHEMA)
    if not isinstance(_ver, int) or isinstance(_ver, bool) or _ver < 1:
        return _community_static_detail("snapshot_schema_invalid", schema=_ver)
    if _ver > COMMUNITY_STATIC_SCHEMA:
        return _community_static_detail(
            "snapshot_schema_newer", version=_ver, maximum=COMMUNITY_STATIC_SCHEMA
        )
    from datetime import datetime, timedelta, timezone

    _st = _stamp_dt(d.get(spec["stamp"]))
    if _st is None:
        return _community_static_detail("snapshot_stamp_missing", field=spec["stamp"])
    # 未来超过一天的快照会压住后续的正常更新，直接拒收。
    if _st > datetime.now(timezone.utc) + timedelta(days=1):
        return _community_static_detail("snapshot_stamp_future", timestamp=d[spec["stamp"]])
    if name == "arb_ratings.json":
        nodes = d.get("nodes")
        if not isinstance(nodes, dict) or len(nodes) < 50:
            return _community_static_detail("snapshot_nodes_short")
        if not all(isinstance(v, dict) and isinstance(v.get("n"), int) for v in nodes.values()):
            return _community_static_detail("snapshot_sample_missing")
        tiers = {"S", "A+", "A", "A-", "F"}
        if any(v.get("tier") not in (None, *tiers) for v in nodes.values()):
            return _community_static_detail("snapshot_tier_invalid")
    elif name == "baro_history.json":
        visits, items = d.get("visits"), d.get("items")
        if not isinstance(visits, list) or len(visits) < 10:
            return _community_static_detail("snapshot_visits_short")
        if not isinstance(items, dict) or len(items) < 50:
            return _community_static_detail("snapshot_items_short")
    return None


def _invalidate_static(name: str) -> None:
    """静态快照换新后清进程内缓存。"""
    try:
        if name == "arb_ratings.json":
            from .. import arbi

            arbi.reset_measured()
        elif name == "baro_history.json":
            from .. import baro

            baro.reset()
    except Exception:  # noqa: BLE001 - 清缓存失败最多是下次重启才生效
        pass


class CommunitySource:
    @staticmethod
    def _community_cache_key(generation: int, name: str) -> str:
        return f"community:{generation}:{name}" if generation else f"community:{name}"

    def _forget_rotation_http(self, key: str):
        # 只撤销该数据文件的短时 HTTP 缓存。保留已校验的运行文件和其它查询。
        self.cache.drop_prefix(
            self._community_cache_key(self._community_generation, ROTATION_FILES[key])
        )

    async def refresh_community_static(self, names: Optional[tuple[str, ...]] = None) -> dict:
        """拉 bot-data 的静态快照（仲裁评级 / 奸商历史 / 紫卡倾向），校验通过且**比本地新**才落盘。

        返回 {文件名: 状态}：refreshed <时间戳> / fresh（本地不旧）/ invalid: 原因 / unavailable。
        落盘后清掉对应模块缓存（arbi / baro 在进程内缓存了整表）。
        """
        out: dict[str, str] = {}
        generation = self._community_generation
        for name in names or tuple(COMMUNITY_STATIC):
            if generation != self._community_generation:
                out[name] = "unavailable"
                continue
            spec = COMMUNITY_STATIC[name]
            payload = await self._community_json(community_static_urls(name))
            if generation != self._community_generation or payload is None:
                out[name] = "unavailable"
                continue
            ok, why = community_static_ok(name, payload)
            if not ok:
                out[name] = f"invalid: {why}"
                self._note_comm(name, "invalid", why, payload.get(spec["stamp"]))
                continue
            local = self._load_json_file(paths.read_path(spec["local"]))
            if not isinstance(local, dict):
                local = {}
            new_t, old_t = (
                _stamp_dt(payload.get(spec["stamp"])),
                _stamp_dt(local.get(spec["stamp"])),
            )
            if old_t is not None and new_t <= old_t:
                out[name] = "fresh"
                self._note_comm(
                    name,
                    "fresh",
                    f"本地 {local.get(spec['stamp'])}",
                    payload.get(spec["stamp"]),
                    local_stamp=local.get(spec["stamp"]),
                )
                continue
            if generation != self._community_generation:
                out[name] = "unavailable"
                continue
            paths.atomic_write_text(
                paths.write_path(spec["local"]),
                json.dumps(payload, ensure_ascii=False, indent=1),
                mode=0o644,
            )
            _invalidate_static(name)
            out[name] = f"refreshed {payload.get(spec['stamp'])}"
            self._note_comm(name, "adopted", "", payload.get(spec["stamp"]))
        return out

    def _note_comm(
        self,
        name: str,
        result: str,
        reason: str = "",
        stamp: str = "",
        *,
        failures: Optional[list[dict]] = None,
        local_stamp: str | None = None,
    ) -> None:
        """记一笔社区快照检查结论（result 取值见 COMMUNITY_RESULTS）。通道由 _community_json 记。"""
        ent = self.community_log.setdefault(name, {})
        ent.update(
            checked_at=time.time(),
            result=result,
            reason=str(reason)[:200],
            reason_code="local_stamp" if local_stamp else result,
            params={"local_stamp": local_stamp} if local_stamp else {},
            observed_at=str(stamp or "") or None,
            stamp=str(stamp or ""),
            failures=failures or [],
        )

    def community_report(self) -> list[dict]:
        """五份社区快照的最近检查记录（按固定顺序；没检查过的给 result=unchecked）。"""
        out = []
        for name, label in COMMUNITY_FILES:
            ent = dict(self.community_log.get(name) or {})
            ent.setdefault("result", "unchecked")
            ent.setdefault("reason_code", ent["result"])
            ent.setdefault("params", {})
            out.append({"name": name, "label": label, **ent})
        return out

    async def _community_json(
        self, urls: tuple[str, ...], *, validator: Optional[Callable[[dict], None]] = None
    ) -> Optional[dict]:
        """读公开仓 bot-data 的社区快照（普通 GET、免盾）。取不到返回 None。

        按候选顺序试；效价另有 Contents API 独立回退。结构和调用方的时效校验
        都通过才缓存并返回，旧镜像继续下一源；全部不可采用才返回 None。
        通道调度规则如下。
          · 上次成功的主机排最前；网络失败的主机冷却 COMMUNITY_COOLDOWN 秒（404 只说明该镜像没这个文件，不冷却）；
          · 全部在冷却时仍试排第一的那个（低频重探，网络恢复能自己回来）；
          · 每条通道只试一次（多通道本身就是重试），整次取数受 COMMUNITY_BUDGET 秒总预算约束。
        """
        generation = self._community_generation
        name = urls[0].rsplit("/", 1)[-1]

        def validate(payload) -> None:
            # 验证放在真实HTTP缓存之前，也会检查升级前遗留的同key坏缓存。
            # 此处只判断文件是否可解析；当前轮次/expiry/本地更新关系仍由消费入口决定。
            try:
                if not isinstance(payload, dict):
                    raise ValueError("不是 JSON 对象")
                if name in COMMUNITY_STATIC:
                    ok, why = community_static_ok(name, payload)
                    if not ok:
                        raise ValueError(why)
                elif name == "valence.json":
                    parsed = parse_community_valence(payload)
                    if any(_stamp_dt(stamp) is None for stamp in parsed["snapshots"].values()):
                        raise ValueError("缺少有效的分段快照时间戳")
                elif name == "acrithis_week.json":
                    # 不在这里判断是否过期，避免把正常旧货单误判为网络故障。
                    from datetime import datetime

                    raw_expiry = str(payload.get("expiry") or "")
                    if raw_expiry.endswith("Z"):
                        raw_expiry = raw_expiry[:-1] + "+00:00"
                    expiry = datetime.fromisoformat(raw_expiry)
                    if expiry.tzinfo is None:
                        raise ValueError("expiry 缺少时区")
                    items = payload.get("items")
                    if (
                        not isinstance(items, list)
                        or not items
                        or any(not isinstance(item, dict) or not item.get("name") for item in items)
                    ):
                        raise ValueError("物品列表缺失或条目缺 name")
                elif name == "natahgasa_week.json":
                    from datetime import datetime

                    raw_expiry = str(payload.get("expiry") or "")
                    if raw_expiry.endswith("Z"):
                        raw_expiry = raw_expiry[:-1] + "+00:00"
                    expiry = datetime.fromisoformat(raw_expiry)
                    if expiry.tzinfo is None:
                        raise ValueError("expiry 缺少时区")
                    ok, why = natahgasa_items_ok(payload.get("items"))
                    if not ok:
                        raise ValueError(why)
            except (ValueError, TypeError, OverflowError) as exc:
                raise _CommunityContentError(f"社区快照结构不合法（{name}）：{exc}") from exc
            if validator is not None:
                validator(payload)

        custom = bool(self.community_base)
        if custom:  # 用户自填地址：只走它，不再回落到本项目 bot-data
            urls = (f"{self.community_base}/{name}",)
        now = time.monotonic()

        def host(u: str) -> str:
            return u.split("/")[2]

        order = sorted(urls, key=lambda u: host(u) != self._comm_good_host)
        live = [u for u in order if self._comm_cool.get(host(u), 0.0) <= now] or order[:1]
        deadline = now + COMMUNITY_BUDGET
        errors: list[str] = []
        failures: list[dict] = []

        def report_failure(code, channel="", *, message="", detail="", url="", limit=160):
            if custom:
                channel = ""
            errors.append((f"{channel}：{message}" if channel else message)[:limit])
            failures.append(
                {"code": code, "channel": channel, "detail": str(detail)[:limit], "url": url}
            )

        content_failed = False
        rejected: list[_CommunitySnapshotRejected] = []
        for i, url in enumerate(live):
            if generation != self._community_generation:
                return None
            left = deadline - time.monotonic()
            if left <= 1.0:
                logger.info("社区快照（%s）超出本次时间预算，余下通道下次再试", name)
                report_failure("budget_exhausted", message="超出本次时间预算")
                break
            # 为尚未尝试的通道留出预算，新增候选不能让末尾镜像永远轮不到。
            cap = min((left - 0.5) / (len(live) - i), COMMUNITY_PER_CHANNEL)
            github_api = not custom and url == COMMUNITY_VALENCE_API_URL
            request_url = url + f"&cb={int(time.time() // 60)}" if github_api else url
            headers = (
                {
                    **_ORACLE_HEADERS,
                    "Accept": "application/vnd.github.raw+json",
                    "X-GitHub-Api-Version": "2026-03-10",
                }
                if github_api
                else _ORACLE_HEADERS
            )
            try:
                data = await _wait_with_timeout(
                    self._fetch_json(
                        request_url,
                        ttl=600,
                        headers=headers,
                        cache_key=self._community_cache_key(generation, name),
                        retries=0,
                        timeout=cap,  # httpx 自己按时中止（主保险）
                        community_mirror=custom,
                        follow_redirects=False if github_api else None,
                        validator=validate,
                    ),
                    timeout=cap + 2.0,  # 外层取消只作兜底
                )
            except _CommunitySnapshotRejected as exc:
                # 旧快照不是网络故障；不冷却整台主机，也不把它记成成功通道。
                rejected.append(exc)
                report_failure("not_adopted", host(url), message=str(exc), detail=str(exc))
                logger.info("社区快照通道 %s 暂不可采用（%s）：%s", host(url), name, exc)
                continue
            except (_CommunityContentError, _JSONResponseRejected) as exc:
                content_failed = True
                # 坏内容是该文件的问题，不让同主机的其它快照一起进入网络冷却。
                logger.info("社区快照通道 %s 内容不可用（%s）：%s", host(url), name, exc)
                report_failure("invalid_content", host(url), message="社区快照结构不合法")
                continue
            except _SourceURLRejected:
                report_failure("private_url", message="数据源地址或跳转未通过网络策略")
                continue
            except Exception as exc:  # noqa: BLE001
                if generation != self._community_generation:
                    return None
                missing = isinstance(exc, WarframeAPIError) and str(exc).startswith("接口不存在")
                if not missing:
                    self._comm_cool[host(url)] = time.monotonic() + COMMUNITY_COOLDOWN
                logger.info(
                    "社区快照通道 %s 不可用（%s）：%s%s",
                    host(url),
                    name,
                    # 超时异常可能没有文本，此时记录异常类型名。
                    str(exc) or type(exc).__name__,
                    "" if missing else f"；冷却 {COMMUNITY_COOLDOWN // 60} 分钟",
                )
                if missing:
                    report_failure(
                        "missing_file", host(url), message="该镜像没有这个文件", limit=80
                    )
                else:
                    # 代理、解析器和 HTTP 客户端的异常可能包含内网地址、响应原文或凭据。
                    # 面板只接收稳定分类、状态码及插件内置的公开源地址。
                    cause = exc.__cause__ or exc
                    timed_out = isinstance(cause, (TimeoutError, httpx.TimeoutException))
                    status = (
                        cause.response.status_code
                        if isinstance(cause, httpx.HTTPStatusError)
                        else None
                    )
                    detail = f"HTTP {status}" if status is not None else ""
                    message = "请求超时" if timed_out else "请求失败"
                    report_failure(
                        "request_timeout" if timed_out else "request_failed",
                        host(url),
                        message=f"{message}（{detail}）" if detail else message,
                        detail=detail,
                        url=url if not custom else "",
                        limit=80,
                    )
                continue
            if generation != self._community_generation:
                return None
            if isinstance(data, dict):
                self._comm_cool.pop(host(url), None)
                if host(url) != self._comm_good_host:
                    if self._comm_good_host is not None or i:
                        logger.info("社区快照改走通道 %s", host(url))
                    self._comm_good_host = host(url)
                self.community_log.setdefault(name, {})["channel"] = host(url)
                return data
        if generation != self._community_generation:
            return None
        self.community_log.setdefault(name, {})["channel"] = ""
        if rejected:
            # 至少一份可解析快照可解释本轮未采用的原因，不误报成断网。
            outcome = next((r for r in rejected if r.result == "fresh"), rejected[-1])
            self._note_comm(
                name, outcome.result, "；".join(errors), outcome.stamp, failures=failures
            )
        else:
            self._note_comm(
                name,
                "invalid" if content_failed else "unavailable",
                "；".join(errors) or ("所有通道都在冷却中" if not live else "取不到"),
                failures=failures,
            )
        return None
