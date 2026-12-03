"""QQ 单聊查价卡。详情与封面地址由调用方按准入配置提供。"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from urllib.parse import urlsplit


PRIVATE_HINT = "请添加机器人为好友，在私聊中发送 wm 和物品名查询价格。"


@dataclass(frozen=True)
class PriceQuote:
    slug: str
    platform: str
    buy: bool
    rank: int | None
    orders: tuple[dict, ...]  # 查价入口已经筛选、按在线状态和价格排序
    title: str
    summary: str
    fallback_text: str


@dataclass(frozen=True)
class PriceSource:
    """在 WM 查询之前绑定原事件，防止异步结果被转用于其他实例或会话。"""

    instance: str
    platform: str
    sender: str
    message_id: str
    group: str
    raw: object
    timestamp: str | None
    private: bool

    @classmethod
    def from_event(cls, event):
        obj = getattr(event, "message_obj", None)
        raw = getattr(obj, "raw_message", None)
        group = getattr(obj, "group_id", "") or ""
        private = (
            getattr(event, "is_private_chat", lambda: False)()
            and not group
            and not getattr(raw, "group_openid", None)
        )
        return cls(
            getattr(event, "get_platform_id", lambda: "")(),
            getattr(event, "get_platform_name", lambda: "")(),
            getattr(event, "get_sender_id", lambda: "")(),
            getattr(obj, "message_id", ""),
            group,
            raw,
            getattr(raw, "timestamp", None),
            private,
        )

    def matches(self, event) -> bool:
        current = self.from_event(event)
        return self.raw is current.raw and self == current


def _https_url(value: str) -> bool:
    if not isinstance(value, str) or not 1 <= len(value) <= 1024:
        return False
    if re.search(r'[\s\x00-\x1f\x7f\\<>"{}|`^]|%(?![0-9A-Fa-f]{2})', value):
        return False
    try:
        url = urlsplit(value)
        host = url.hostname
        if (
            url.scheme != "https"
            or not host
            or url.username is not None
            or url.port == 0
            or url.netloc.endswith(":")
        ):
            return False
        if url.netloc.startswith("["):
            return bool(
                re.fullmatch(r"\[[0-9a-fA-F:.]+\](?::[0-9]+)?", url.netloc)
                and ipaddress.IPv6Address(host).is_global
            )
        dns = host.encode("idna").decode("ascii").removesuffix(".")
    except (UnicodeError, ValueError):
        return False
    if re.fullmatch(r"[0-9.]+", dns):
        try:
            return ipaddress.IPv4Address(dns).is_global
        except ValueError:
            return False
    return (
        len(dns) <= 253
        and "." in dns
        and all(
            re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label, re.I)
            for label in dns.split(".")
        )
    )


def price_card_url(template, slug: str) -> str:
    """仅在管理员配置的 HTTPS 路径中展开物品标识，保持域名固定。"""
    if (
        not isinstance(template, str)
        or not isinstance(slug, str)
        or not re.fullmatch(r"[a-z0-9_-]+", slug)
    ):
        return ""
    url = template.replace("{slug}", slug)
    if not _https_url(url):
        return ""
    try:
        path = urlsplit(template).path
    except ValueError:
        return ""
    if template.count("{slug}") != path.count("{slug}"):
        return ""
    return url


def build_tuwen(*, title: str, description: str, url: str, pic_url: str) -> dict | None:
    """返回可发送的正文。任一字段越界或 URL 不合法时，由消息层使用文字回退。"""
    for value, limit in ((title, 50), (description, 200)):
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            return None
    if not _https_url(url) or not _https_url(pic_url):
        return None
    return {
        "msg_type": 8,
        "card": {
            "type": "tuwen",
            "content": {"title": title, "description": description, "url": url, "pic_url": pic_url},
        },
    }


def build_price_card(quote: PriceQuote, *, url: str, pic_url: str) -> dict | None:
    """使用已筛选订单的本地化摘要。URL 由受信配置按 quote.slug 选取。"""
    return build_tuwen(
        title=quote.title,
        description=f"{quote.platform.upper()} · {quote.summary}",
        url=url,
        pic_url=pic_url,
    )
