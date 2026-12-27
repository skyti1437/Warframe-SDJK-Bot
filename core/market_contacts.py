# -*- coding: utf-8 -*-
"""市场行公开游戏昵称与可复制交易密语。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_ALIAS = re.compile(r"[\w.*-]+(?: [\w.*-]+)*(?:#[0-9]{0,8})?")
_SUFFIX = re.compile(r"[A-Za-z][A-Za-z-]{0,47}")


def public_name(user) -> str:
    """原样保留公开游戏昵称；绝不回退到账号 ID 或个人主页链接。"""
    value = user.get("ingame_name") if isinstance(user, dict) else None
    if not isinstance(value, str) or not 1 <= len(value) <= 64:
        return ""
    if not _ALIAS.fullmatch(value) or not any(c.isalnum() for c in value.split("#")[0]):
        return ""
    return value


def whisper_target(name: str) -> str:
    # 跨平台主机/移动端昵称可能含空格，/w 目标需要单引号包裹。
    return f"'{name}'" if " " in name else name


def item_text(value) -> str:
    if not isinstance(value, str) or not 1 <= len(value) <= 160:
        return ""
    if not value.isprintable() or '"' in value or "/" in value or "\\" in value:
        return ""
    return value.strip()


def riven_name(weapon: str, affix) -> str:
    """Riven.Market 分别给出武器名和紫卡后缀，组合为展示/密语物品名。"""
    return (
        weapon.replace("_", " ")
        + " "
        + (affix if isinstance(affix, str) and _SUFFIX.fullmatch(affix) else "Riven")
    )


@dataclass(frozen=True)
class ListingContact:
    ingame: bool
    message: str = field(default="", repr=False)
    source: str = ""
    buyer: bool = False


def auction_contact(auction, item_name, *, dual=False) -> ListingContact:
    owner = auction.get("owner") or {}
    name = public_name(owner)
    ingame = owner.get("status") == "ingame"
    rm = dual and auction.get("_source") == "rm"
    source = ("RM" if rm else "WM") if dual else ""
    item = item_text(item_name)
    if not name or not item:
        return ListingContact(ingame, source=source)
    target = whisper_target(name)
    site = "riven.market" if rm else "warframe.market"
    price = auction.get("buyout_price")
    if type(price) is not int or price < 1:
        return ListingContact(ingame, source=source)
    body = f'I want to buy: "{item}" for {price} platinum.'
    return ListingContact(ingame, f"/w {target} Hi! {body} ({site})", source)
