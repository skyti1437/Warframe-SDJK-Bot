"""上游错误分类、脱敏和便于玩家理解的提示。"""

from __future__ import annotations

import re

from .. import i18n
from ..ui_messages import ui

# DE 源不包含、且外部独立源（10o.io）被网络环境阻断时给出降级提示。
# 文案要求：① 说明为什么没有 ② **给出可执行的替代指令** —— 只说「不可用」
# 等于把用户堵死，本项目把「静默/无出路」视为最高优先级缺陷。
# ★ 提示里提到的每个指令名都必须是 COMMAND_ALIASES 里真实存在的，
#   否则等于把用户引到第二条死路（曾误写「钢铁」「资源」两个不存在的指令）。
_EXTERNAL_ONLY = {
    "arbitration": "仲裁实时数据源（10o.io）已停摆。\n"
    "可用替代：\n"
    "· 「仲裁」查看当前与下一小时场次（已改用 arbi.wf.wiki 确定性排期）\n"
    "· 「仲裁表」查看整周排期\n"
    "· 「仲裁 生存」按任务类型筛选",
    "steelPath": "钢铁之路轮换需要外部数据源，DE 直连模式下拿不到。\n"
    "可用替代：\n"
    "· 「侵袭」查看当前钢铁之路侵袭任务\n"
    "· 「裂隙 钢铁」筛选钢铁之路模式的裂隙\n"
    "· 「仲裁」查看钢铁之路仲裁场次",
}


class WarframeAPIError(Exception):
    """统一的接口错误（含降级提示语）。"""


class _DEWorldstateRejected(WarframeAPIError):
    """该 DE 地址或原包未通过校验，可继续尝试后备地址。"""


class _CommunitySnapshotTimeError(WarframeAPIError):
    def __init__(self, *, expired: bool):
        self.expired = expired
        detail = (
            "社区世界状态不可用：快照时间戳过期"
            if expired
            else "社区世界状态不可用：快照时间戳超前"
        )
        super().__init__(detail)


class _WorldstateFallbackError(WarframeAPIError):
    def __init__(self, community: WarframeAPIError):
        self.community = community
        super().__init__(f"DE 世界状态拒绝访问（HTTP 403）；{community}")


class _JSONResponseRejected(WarframeAPIError):
    """响应大小或编码超出读取限制。"""


class _WikiRetryLater(WarframeAPIError):
    """上游要求退避；本轮不能换传输再次请求同一 wiki。"""


class _SourceURLRejected(WarframeAPIError):
    """候选数据源未通过出站地址策略。"""


class _WikiRequestRejected(WarframeAPIError):
    """源站明确拒绝或返回重定向；本轮不再换传输请求。"""


class _CommunitySnapshotRejected(WarframeAPIError):
    """结构合法但当前不可采用；逐源继续，不当作网络故障。"""

    def __init__(self, result: str, reason: str, stamp: str):
        super().__init__(reason)
        self.result = result
        self.stamp = stamp


class _CommunityContentError(WarframeAPIError):
    """社区通道可达但快照结构不可用；不作为整台主机的网络故障冷却。"""


class _WMV1ContentError(WarframeAPIError):
    """WM v1 信封不符合消费契约；不能当空结果，也不靠去筛选条件重试。"""


class _WMStatisticsFieldError(_WMV1ContentError):
    """信封和行结构完整，数值异常的响应不能进入共享缓存。"""

    def __init__(self, closed: dict):
        super().__init__("warframe.market 返回结构异常（成交统计数值），请稍后再试")
        self.closed = closed


# ---------------------------------------------------------------------------
# 报错脱敏：异常原文（上游 URL / httpx 异常 / FlareSolverr 内网地址）只进日志，
# 发到群里的只保留「哪个数据源 + 怎么办」。调用方：main.py 指令总入口、各 commands。
# ---------------------------------------------------------------------------
_ERR_URL_RE = re.compile(r"https?://[^\s'\"<>()（）\[\]，,]+")

# IPv4（可带端口）以及 httpx/OSError 的元组写法 ('172.17.0.1', 8191)
_ERR_IP_RE = re.compile(
    r"\(\s*'\d{1,3}(?:\.\d{1,3}){3}'\s*,\s*\d{1,5}\s*\)|\b\d{1,3}(?:\.\d{1,3}){3}(?::\d{1,5})?\b"
)

# (关键词, 对外展示的数据源名)；按顺序取第一个命中
_ERR_SOURCES: tuple[tuple[str, str], ...] = (
    ("de 世界状态", "DE 世界状态"),
    ("flaresolverr", "FlareSolverr（CF 绕过代理）"),
    ("warframe.market", "warframe.market"),
    ("wm v2", "warframe.market"),
    ("紫卡周报", "DE 官方紫卡周报"),
    ("warframestat", "warframestat.us"),
    ("huijiwiki", "灰机 wiki"),
    ("wf.wiki", "arbi.wf.wiki"),
    ("wiki.warframe", "Warframe wiki"),
    ("valence", "Warframe wiki（言录使数据）"),
    ("倾向表", "Warframe wiki（紫卡倾向表）"),
    ("warframe.com", "DE 官方接口"),
    ("社区世界状态", "社区世界状态"),
    ("世界状态", "DE 官方接口"),
)

# 这些前缀的报错文本里拼了上游原文（URL / 异常串 / 内网地址）⇒ 整句换成通用提示
_ERR_RAW_PREFIXES = (
    "请求失败（",
    "接口不存在或暂未开放：",
    "FlareSolverr 不可用",
    "DE 紫卡周报拉取失败：",
    "WM v2 接口错误：",
    "valence ",
    "wiki 倾向表解析异常",
    "社区世界状态不可用：",
    "社区世界状态暂不可用",
    "wiki HTTP 不可用且 FlareSolverr 已关闭：",
)


def error_source(text: str) -> str:
    """从报错原文里认出数据源名（不认识返回空串）。"""
    low = str(text).lower()
    for key, label in _ERR_SOURCES:
        if key in low:
            return label
    return ""


def redact_error_text(text: str) -> str:
    """去掉文本里的 URL（换成数据源名）与 IP/端口（换成「内部地址」）。"""

    def _url(m: re.Match) -> str:
        return error_source(m.group(0)) or "上游接口"

    out = _ERR_URL_RE.sub(_url, str(text))
    return _ERR_IP_RE.sub("内部地址", out)


# 英文模式：数据源展示名
_ERR_SOURCES_EN = {
    "DE 世界状态": "DE world state",
    "FlareSolverr（CF 绕过代理）": "FlareSolverr (CF bypass proxy)",
    "DE 官方接口": "The DE official API",
    "社区世界状态": "Community world state",
    "DE 官方紫卡周报": "The DE official Riven weekly report",
    "灰机 wiki": "Huiji wiki",
    "Warframe wiki（言录使数据）": "Warframe wiki (Acrithis data)",
    "Warframe wiki（紫卡倾向表）": "Warframe wiki (Riven disposition table)",
    "上游接口": "The upstream API",
}

# 英文模式：无替代指令的外部源停摆提示（与 _EXTERNAL_ONLY 的中文原文一一对应）
_EXTERNAL_ONLY_EN = {
    "arbitration": "The live Arbitration data source (10o.io) is down.\n"
    "Alternatives:\n"
    "- arbitration: current and next-hour missions (now from the arbi.wf.wiki fixed schedule)\n"
    "- arbtable: the full weekly schedule\n"
    "- arbitration survival: filter by mission type",
    "steelPath": "Steel Path rotation needs an external data source, which is not available in "
    "direct DE mode.\n"
    "Alternatives:\n"
    "- incursions: current Steel Path Incursions\n"
    "- fissures steelpath: Steel Path fissures\n"
    "- arbitration: Steel Path Arbitration missions",
}

# 英文模式：本插件自己写的中文降级提示 -> 英文（按顺序取第一个命中；其余含中文的原文一律不透传）
_ERR_PLUGIN_EN: tuple[tuple[str, str], ...] = (
    ("请求额度繁忙", "warframe.market request quota is busy, please try again later"),
    ("限速", "warframe.market is rate-limiting requests, please try again later"),
    ("部件表暂不可用", "WM set parts are temporarily unavailable, please try again later"),
    ("WM 请求被拒绝", "warframe.market rejected the request, please contact an admin"),
    ("WM 重定向已拒绝", "warframe.market redirected the request, please contact an admin"),
    ("客户端已关闭", "The plugin is reloading or shutting down, please try again shortly"),
    (
        "自填地址指向受限网络",
        "The configured address points to a restricted network, request not sent",
    ),
    ("返回结构异常", "The data source returned an unexpected response, please try again later"),
    ("世界状态访问被拒绝", "DE world state access was denied (HTTP 403), please contact an admin"),
    ("世界状态返回异常", "DE world state returned an unexpected response, please try again later"),
    (
        "这一段解析失败",
        "That part of the world state failed to parse, other features are unaffected, please try again later",
    ),
    ("世界状态", "World state data is temporarily unavailable, please try again later"),
    (
        "价格排行刷新保护中",
        "Price ranking refresh is protected, please try again 30 minutes after the current round ends",
    ),
    ("词条无法完整转换", "Some stats cannot be fully converted into a market query"),
    ("FlareSolverr", "The CF bypass proxy is unavailable, please try again later"),
    ("wiki", "The wiki data source is temporarily unavailable, please try again later"),
)

_CJK_RE = re.compile(r"[\u3400-\u9fff\uff00-\uffef\u3000-\u303f]")


def _public_error_text_en(msg: str) -> str:
    """``public_error_text`` 的英文出口：只改返回值，判断仍按中文原文前缀。"""
    if msg.startswith(_ERR_RAW_PREFIXES):
        zh_src = error_source(msg) or "上游接口"
        src = _ERR_SOURCES_EN.get(zh_src, zh_src)
        if msg.startswith("接口不存在或暂未开放"):
            return f"{src} endpoint does not exist or is not open yet, please try again later"
        status_match = re.search(r"(?:\bHTTP\s+|\berror\s+['\"])([45]\d{2})\b", msg, re.I)
        if status_match:
            status = int(status_match[1])
            if status == 403:
                return f"{src} denied access (HTTP 403), please ask an admin to check the data source connection"
            if status == 429:
                return f"{src} is rate-limiting requests (HTTP 429), please try again later"
            if status >= 500:
                return f"{src} service error (HTTP {status}), please resend in a moment"
            return f"{src} request failed (HTTP {status}), please ask an admin to check the data source config"
        if re.search(r"timeout|timed out|超时", msg, re.I):
            return f"{src} request timed out, please resend in a moment"
        return f"{src} is temporarily unavailable (connection or response error), please resend in a moment"
    for key, text in _EXTERNAL_ONLY.items():
        if msg == text.strip():
            return _EXTERNAL_ONLY_EN[key]
    for key, text in _ERR_PLUGIN_EN:
        if key in msg:
            return text
    cleaned = redact_error_text(msg)
    if not cleaned or _CJK_RE.search(cleaned):
        return "The data source is temporarily unavailable, please try again later"
    return cleaned


_ERR_SOURCE_KEYS = {
    "DE 世界状态": "api.source_de_ws",
    "FlareSolverr（CF 绕过代理）": "api.source_flaresolverr",
    "DE 官方接口": "api.source_de_api",
    "社区世界状态": "api.source_community_ws",
    "DE 官方紫卡周报": "api.source_riven_weekly",
    "灰机 wiki": "api.source_huiji",
    "Warframe wiki（言录使数据）": "api.source_valence",
    "Warframe wiki（紫卡倾向表）": "api.source_disposition",
    "上游接口": "api.source_upstream",
}

_EXTERNAL_ONLY_UI_KEYS = {
    "arbitration": "api.external_only_arbitration",
    "steelPath": "api.external_only_steel_path",
}

_ERR_PLUGIN_UI_KEYS: tuple[tuple[str, str], ...] = (
    ("请求额度繁忙", "api.plugin_quota_busy"),
    ("限速", "api.plugin_rate_limit"),
    ("部件表暂不可用", "api.plugin_parts_unavailable"),
    ("WM 请求被拒绝", "api.plugin_wm_rejected"),
    ("WM 重定向已拒绝", "api.plugin_wm_redirect"),
    ("客户端已关闭", "api.plugin_closing"),
    ("自填地址指向受限网络", "api.plugin_restricted_net"),
    ("返回结构异常", "api.plugin_bad_shape"),
    ("世界状态访问被拒绝", "api.plugin_ws_403"),
    ("世界状态返回异常", "api.plugin_ws_bad_shape"),
    ("这一段解析失败", "api.plugin_ws_parse_fail"),
    ("世界状态", "api.plugin_ws_unavailable"),
    ("价格排行刷新保护中", "api.plugin_rank_protected"),
    ("词条无法完整转换", "api.plugin_stat_convert_fail"),
    ("FlareSolverr", "api.plugin_flaresolverr"),
    ("wiki", "api.plugin_wiki"),
)


def _public_error_text_tc(msg: str) -> str:
    """``public_error_text`` 的繁中资产包出口：所有对外提示走审校 UI 键，不透传简中原文。"""
    if msg.startswith(_ERR_RAW_PREFIXES):
        zh_src = error_source(msg) or "上游接口"
        src = ui(_ERR_SOURCE_KEYS[zh_src]) if zh_src in _ERR_SOURCE_KEYS else zh_src
        if msg.startswith("接口不存在或暂未开放"):
            return ui("api.error_not_open", src=src)
        status_match = re.search(r"(?:\bHTTP\s+|\berror\s+['\"])([45]\d{2})\b", msg, re.I)
        if status_match:
            status = int(status_match[1])
            if status == 403:
                return ui("api.error_http_403", src=src)
            if status == 429:
                return ui("api.error_http_429", src=src)
            if status >= 500:
                return ui("api.error_http_5xx", src=src, status=status)
            return ui("api.error_http_4xx", src=src, status=status)
        if re.search(r"timeout|timed out|超时", msg, re.I):
            return ui("api.error_timeout", src=src)
        return ui("api.error_unavailable", src=src)
    for key, text in _EXTERNAL_ONLY.items():
        if msg == text.strip() and key in _EXTERNAL_ONLY_UI_KEYS:
            return ui(_EXTERNAL_ONLY_UI_KEYS[key])
    for key, ui_key in _ERR_PLUGIN_UI_KEYS:
        if key in msg:
            return ui(ui_key)
    cleaned = redact_error_text(msg)
    if not cleaned or _CJK_RE.search(cleaned):
        return ui("api.error_generic")
    return cleaned


def refresh_receipt(value: str, *, pulled: bool = False) -> dict:
    """把旧刷新协议的机器状态转换成面板回执。"""
    status, _, detail = value.partition(" ")
    params = {}
    if status == "refreshed":
        code = "updated"
        if "(community)" in detail:
            code = "community"
        elif "(wfhelper)" in detail:
            code = "wfhelper"
        elif pulled:
            code = "wiki"
        if detail and detail[0].isdigit():
            params["timestamp"] = detail.partition(" ")[0]
    elif status == "not-updated":
        code = "unchanged"
    elif status in {"fresh", "unavailable", "no-community", "failed", "unchanged"}:
        code = status.replace("-", "_")
    elif status == "invalid:":
        code = "invalid"
    else:
        code = "unconfirmed"
    return {"status": code, "code": "refresh." + code, "params": params}


def public_error_text(exc: BaseException | str) -> str:
    """把接口异常转成可以发到群里的提示（详情由调用方写日志）。

    * 本插件自己写的降级提示（限速 / 数据源停摆 / 开关关闭等）原样保留，仅兜底去 URL/IP；
    * 拼了上游原文的（见 ``_ERR_RAW_PREFIXES``）整句换成「<数据源> 暂时不可用，请稍后再试」。
    英文与繁中模式只翻译返回值（判断依据仍是中文原文），无法归类的中文原文不透传。
    """
    if isinstance(exc, BaseException) and not isinstance(exc, WarframeAPIError):
        return ui("api.error_generic")
    if isinstance(exc, _WorldstateFallbackError):
        return "\n".join((ui("api.de_worldstate_denied"), public_error_text(exc.community)))
    if isinstance(exc, WarframeAPIError) and isinstance(exc.__cause__, _CommunitySnapshotTimeError):
        exc = exc.__cause__
    if isinstance(exc, _CommunitySnapshotTimeError):
        if exc.expired:
            return ui("api.community_snapshot_expired")
        return ui("api.community_snapshot_future")
    msg = str(exc).strip()
    if i18n.uses_tc_pack():
        return _public_error_text_tc(msg)
    if i18n.is_en():
        return _public_error_text_en(msg)
    if msg.startswith(_ERR_RAW_PREFIXES):
        src = error_source(msg) or "上游接口"
        if msg.startswith("接口不存在或暂未开放"):
            return f"{src} 接口不存在或暂未开放，请稍后再试"
        # HTTP 拒绝、服务错误和超时是不同故障；只展示状态码，保留 URL/凭据脱敏。
        status_match = re.search(r"(?:\bHTTP\s+|\berror\s+['\"])([45]\d{2})\b", msg, re.I)
        if status_match:
            status = int(status_match[1])
            if status == 403:
                return f"{src} 拒绝访问（HTTP 403），请联系管理员检查数据源连接"
            if status == 429:
                return f"{src} 请求受限（HTTP 429），请稍后再试"
            if status >= 500:
                return f"{src} 服务异常（HTTP {status}），请稍后重发一次"
            return f"{src} 请求失败（HTTP {status}），请联系管理员检查数据源配置"
        if re.search(r"timeout|timed out|超时", msg, re.I):
            return f"{src} 请求超时，请稍后重发一次"
        return f"{src} 暂时不可用（连接或响应异常），请稍后重发一次"
    return redact_error_text(msg) or "上游接口暂时不可用，请稍后再试"
