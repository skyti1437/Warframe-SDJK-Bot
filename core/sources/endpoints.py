"""随包数据位置、上游地址、取数预算及平台代码。无网络与运行实例。"""

from __future__ import annotations

import os
import re
from urllib.parse import urlsplit, urlunsplit

from .. import __version__ as _CORE_VERSION, paths

DATA_DIR = paths.PKG_DATA  # 包内静态数据（只读）

# 运行期写盘的文件名（排行落盘 / 快照 / 缓存）：实际路径经 core.paths 解析到
# data/plugin_data/<插件名>，绝不写插件包目录（AstrBot 插件规范要求）。
RANKS_NAME = "wm_ranks.json"  # 价格排行全量落盘（后台爬取）
RIVEN_RT_NAME = "riven_rt.json"  # 紫卡实时排行快照（WM 拍卖；2026-10-23 加）
RIVEN_RT_TOP_PRICES = 20  # 算「前 N 条中位价」的 N
RIVEN_RT_MANUAL_COOLDOWN = 600  # 手动「紫卡排行 刷新」两次启动的最短间隔（秒）
RANK_MIN_COVERAGE = 0.8  # 价格排行整轮成功率 ≥ 此值才刷新 ts（维护者 2026-10-17 定）
WIKI_DISP_NAME = "de/wiki_disp.json"  # wiki 变体倾向快照（2026-10 倾向取消后冻结，只作旧截图判据）
ROTATION_REVISIONS_NAME = "rotation_revisions.json"  # 仅运行目录：已处理的源页修订与业务指纹
ACRITHIS_WEEK_NAME = "de/acrichis_week.json"  # 言录使本周货单（运行期覆盖包内种子）
NATAHGASA_WEEK_NAME = "de/natahgasa_week.json"  # 娜塔喀萨本周货单（运行期覆盖包内种子）
STOREITEMS_ZH_NAME = "de/storeitems_zh.json"  # StoreItems 路径 → 官方简中名（警报换名）
ACRITHIS_CURRENT_URL = (
    "https://wiki.warframe.com/w/Acrithis/Current_Offerings?action=raw"  # 社区当期 5 件上报页
)

NATAHGASA_WIKI_URL = (
    "https://wiki.warframe.com/w/Natahgasa?action=raw"  # 英文 Wiki 娜塔喀萨当期 Wares 页
)

# 该页最近修订时间（防陈旧闸门用；2026-10-05 立——wiki 把 observed 改成了魔法词，
# 恒等于「今天」，原「observed ≥ 本周一」判据失效，改用修订时间戳）
ACRITHIS_REVISION_API = (
    "https://wiki.warframe.com/api.php?action=query&prop=revisions"
    "&titles=Acrithis/Current_Offerings&rvprop=timestamp&rvlimit=1&format=json&maxlag=5"
)

NATAHGASA_REVISION_API = (
    "https://wiki.warframe.com/api.php?action=query&prop=revisions"
    "&titles=Natahgasa&rvprop=timestamp&rvlimit=1&format=json&maxlag=5"
)

# 信条/终幕源页的最近修订时间（2026-10-18 立）：wiki 是玩家人工上报，换轮后常拖几小时才有人改
# （10-02 拖 12h、10-03 终幕拖 18h、10-18 信条）；页面最后修订早于本轮起点 ⇒ 页面上还是上一轮
VALENCE_REVISION_API = (
    "https://wiki.warframe.com/api.php?action=query&prop=revisions"
    "&titles=Tenet_Weapons|Coda_Weapons&rvprop=timestamp&format=json&maxlag=5"
)

# 效价加成（信条/终幕）的**真源页**：Reset 页那两段是 {{#lst:}} 跨页嵌入、走 MediaWiki
# 解析缓存 —— 换批当天会吐**旧表**（2026-10-15 事故：00:05 对齐刷新抓到上一批，整轮数据
# 钉死）。源页 wikitext 无解析缓存，且 A/B 两批**同页全量**（一次抓取两批齐全）。
ROTATION_PAGES = {
    "tenet": "Tenet Weapons",
    "coda": "Coda Weapons",
    "acrithis": "Acrithis/Current Offerings",
}

ROTATION_REVISION_API = (
    "https://wiki.warframe.com/api.php?action=query&prop=revisions"
    "&titles=Tenet_Weapons|Coda_Weapons|Acrithis/Current_Offerings"
    "&rvprop=ids|timestamp&format=json&maxlag=5"
)

WIKI_RAW_CODA = "https://wiki.warframe.com/w/Coda_Weapons?action=raw"
WIKI_RAW_TENET = "https://wiki.warframe.com/w/Tenet_Weapons?action=raw"

# 公开分支只读快照。Raw 与两条镜像共用文件名、站点和优先级。
_REPO_SLUG = "skyti1437/Warframe-SDJK-Bot"
COMMUNITY_SNAPSHOT_BASE = f"https://raw.githubusercontent.com/{_REPO_SLUG}/bot-data"


def community_static_urls(name: str) -> tuple[str, ...]:
    return (
        f"{COMMUNITY_SNAPSHOT_BASE}/{name}",
        f"https://cdn.jsdelivr.net/gh/{_REPO_SLUG}@bot-data/{name}",
        f"https://gcore.jsdelivr.net/gh/{_REPO_SLUG}@bot-data/{name}",
    )


# Contents API 直接返回原始文件，不随重定向。
COMMUNITY_VALENCE_API_URL = (
    f"https://api.github.com/repos/{_REPO_SLUG}/contents/valence.json?ref=bot-data"
)
COMMUNITY_VALENCE_URL, *_VALENCE_MIRRORS = community_static_urls("valence.json")
COMMUNITY_VALENCE_URLS = (COMMUNITY_VALENCE_URL, COMMUNITY_VALENCE_API_URL, *_VALENCE_MIRRORS)
COMMUNITY_ACRITHIS_URLS = community_static_urls("acrithis_week.json")
COMMUNITY_NATAHGASA_URLS = community_static_urls("natahgasa_week.json")
COMMUNITY_ACRITHIS_URL = COMMUNITY_ACRITHIS_URLS[0]
COMMUNITY_NATAHGASA_URL = COMMUNITY_NATAHGASA_URLS[0]
COMMUNITY_STATIC_SCHEMA = 1
COMMUNITY_STATIC = {
    "arb_ratings.json": {"local": "arb_ratings.json", "stamp": "_updated", "label": "仲裁评级"},
    "baro_history.json": {
        "local": "baro_history.json",
        "stamp": "fetched",
        "label": "奸商到访历史",
    },
}

# 运维面板展示顺序 + 中文名；检查结论取值（面板按此上色）
COMMUNITY_FILES = (
    ("valence.json", "元素加成"),
    ("acrithis_week.json", "言录使货单"),
    ("natahgasa_week.json", "娜塔喀萨货单"),
    ("arb_ratings.json", "仲裁评级"),
    ("baro_history.json", "奸商到访历史"),
)

COMMUNITY_RESULTS = {
    "adopted": "已采用新快照",
    "fresh": "远端不比本地新",
    "local_ok": "本地仍有效，本次未拉取",
    "stale": "远端是上一轮的旧快照",
    "invalid": "校验不过，未采用",
    "unavailable": "取不到",
    "unchecked": "本次启动后还没检查",
}

COMMUNITY_COOLDOWN = 1800  # 社区通道网络失败后冷却（秒）
COMMUNITY_BUDGET = 30.0  # 一次社区取数的总时间预算（秒）

# 限制单条社区通道耗时，给同一次取数中的备用镜像留出预算。
COMMUNITY_PER_CHANNEL = 10.0


def normalize_community_base(raw: str) -> str:
    """规范化可拼接 JSON 文件名的 HTTP(S) 基址。不合法的旧配置回落默认。"""
    from ipaddress import ip_address

    if not isinstance(raw, str):
        return ""
    value = raw.strip()
    if re.search(r"[\s\x00-\x1f\x7f\\?#]", value):
        return ""
    try:
        parts = urlsplit(value)
        host = parts.hostname
        port = parts.port
        if (
            parts.scheme not in ("http", "https")
            or not host
            or parts.username is not None
            or port == 0
            or not re.fullmatch(r"(?:\[[^\[\]]+\]|[^:\[\]]+)(?::[0-9]+)?", parts.netloc)
        ):
            return ""
        try:
            ip_address(host)
        except ValueError:
            labels = host.removesuffix(".").encode("idna").decode("ascii").split(".")
            if any(
                not re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label)
                for label in labels
            ) or all(label.isdecimal() for label in labels):
                return ""
    except ValueError:
        return ""
    return urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"), "", ""))


# Cloudflare 绕过代理（FlareSolverr）：wiki.warframe.com 等对非浏览器 403。
# 服务器上跑一个 flaresolverr 容器后自动启用；插件跑在 astrbot 容器里，
# 127.0.0.1 到不了宿主机端口，所以按候选顺序试（容器名 → docker0 网关 → 本机）。
# ★ 这些只是**默认值**：开源版用户可以在配置面板里自己填地址
#   （``flaresolverr_urls``，逗号/换行分隔），或直接关掉（``flaresolverr_enabled``）。
FLARESOLR_URLS = (
    [os.environ["WF_FLARESOLR"]]
    if os.environ.get("WF_FLARESOLR")
    else ["http://flaresolverr:8191/v1", "http://172.17.0.1:8191/v1", "http://127.0.0.1:8191/v1"]
)

TTL_FLARE = 3600


def parse_url_list(raw: str) -> list[str]:
    """把面板里填的「地址列表」文本切成候选地址。

    支持逗号 / 换行 / 分号分隔；缺 ``/v1`` 结尾时自动补上（FlareSolverr
    的 API 端点是 ``/v1``，用户常常只填 ``http://host:8191``）。
    填了非法内容返回空列表 —— 由调用方决定回退到默认值，不静默猜。
    """
    out: list[str] = []
    for tok in re.split(r"[,;\s]+", (raw or "").strip()):
        tok = tok.strip().rstrip("/")
        if not tok:
            continue
        if not tok.startswith(("http://", "https://")):
            continue
        if not tok.endswith("/v1"):
            tok += "/v1"
        if tok not in out:
            out.append(tok)
    return out


RIVEN_WEEKLY_NAME = "riven_weekly.json"  # DE 官方紫卡周报快照
DE_RIVEN_WEEKLY = "https://www-static.warframe.com/repos/weeklyRivens{plat}.json"

# ---------------------------------------------------------------------------
# 社区快照（公开仓 bot-data 分支）的校验 —— 全是纯函数，离线可单测
# ---------------------------------------------------------------------------
# 纪律与两条刷新路径一致：**校验不过就绝不采用**（宁可退回随包种子，也不拿
# 残缺/过期/更旧的数据覆盖已有快照）。
# WFHelper 公开接口免登录，可查询信条及终幕 A/B 两批的元素加成。
# 数据同样来自 Wiki 玩家上报，可作为社区快照和 Wiki 之外的备用通道。
WFHELPER_VALENCE_URL = "https://api.wfhelper.com/v1/adversary-vendors"
_DE_RIVEN_PLATFORM = {
    "pc": "PC",
    "ps": "PS4",
    "ps4": "PS4",
    "xb": "XB1",
    "xb1": "XB1",
    "sw": "SWITCH",
    "switch": "SWITCH",
}

TTL_RIVEN_WEEKLY = 6 * 3600


def _de_riven_platform(platform: str) -> str:
    """统一解析器平台码、旧接口别名和官方文件平台名。"""
    return _DE_RIVEN_PLATFORM.get(str(platform or "pc").strip().lower(), "PC")


DEFAULT_DE_WORLDSTATE = "https://api.warframe.com/cdn/worldState.php"


def parse_de_worldstate_urls(raw: str) -> list[str]:
    """DE 原包地址支持逗号与换行分隔，保留自填镜像的完整路径。"""
    urls = (part.strip() for part in re.split(r"[,\r\n]+", raw or ""))
    return list(
        dict.fromkeys(
            DEFAULT_DE_WORLDSTATE if url.rstrip("/") == DEFAULT_DE_WORLDSTATE else url
            for url in urls
            if url
        )
    ) or [DEFAULT_DE_WORLDSTATE]


DEFAULT_WORLDSTATE_BASE = "https://api.warframestat.us"
_WORLDSTATE_BUNDLE_SECTIONS = frozenset(
    {
        "timestamp",
        "cetusCycle",
        "earthCycle",
        "vallisCycle",
        "cambionCycle",
        "duviriCycle",
        "zarimanCycle",
        "fissures",
        "voidStorms",
        "sortie",
        "archonHunt",
        "voidTrader",
        "dailyDeals",
        "nightwave",
        "alerts",
        "invasions",
        "news",
        "constructionProgress",
        "synthTargets",
        "syndicateMissions",
        "deepArchimedea",
        "temporalArchimedea",
        "descendia",
        "calendar",
        "goals",
        "conclaveChallenges",
        "primeVault",
        "clanRewards",
        "flashSales",
    }
)

DEFAULT_WM_V2_BASE = "https://api.warframe.market/v2"
DEFAULT_WM_BASE = "https://api.warframe.market/v1"  # 仅拍卖（v2 未开放拍卖端点）

# browse.wf 的 oracle：赏金轮换 / 扎里曼派系 / 各派系本轮节点与挑战。
# 站点对无 UA 的请求直接 403，所以必须带一个像浏览器的 UA。
# 算法开源在 github.com/calamity-inc/wf.browse.oracle（.pluto 脚本可读）。
DEFAULT_ORACLE_BASE = "https://oracle.browse.wf"
_ORACLE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "application/json",
}

# 各端点 TTL（秒）：周期类短缓存，字典类长缓存
TTL_WORLDSTATE_FAST = 30  # 裂隙/警报/周期等
TTL_WORLDSTATE_MID = 120  # 突击/奸商/电波等
TTL_DE_RAW = 30  # DE 原始包（全端点共用）
TTL_WM_ITEMS = 24 * 3600  # WM 物品字典
TTL_WM_ORDERS = 90  # 订单
TTL_WM_AUCTIONS = 90  # 紫卡拍卖
TTL_WM_STATS = 1800  # v1 价格统计（48h/90d）
TTL_WM_DUCATS = 30 * 60  # v1 tools/ducats 榜单（整点更新一次）
TTL_WIKI = 6 * 3600
USER_AGENT = (
    f"warframe-sdjk/{_CORE_VERSION} "
    "(AstrBot plugin; +https://github.com/skyti1437/Warframe-SDJK-Bot)"
)

# 内部平台码 -> WM v2 Platform 头
_WM_PLATFORM = {
    "pc": "pc",
    "ps": "ps4",
    "ps4": "ps4",
    "xb": "xbox",
    "xbox": "xbox",
    "sw": "switch",
    "switch": "switch",
}

_WIKI_BYTES = 2_000_000
_FLARE_ENVELOPE_BYTES = 6 * 1024 * 1024
_WIKI_TOTAL_SECONDS = 135.0
_WEEKLY_REFRESH_SECONDS = 300.0
_WEEKLY_FAILURE_SECONDS = 30.0
