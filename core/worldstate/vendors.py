"""虚空商人、每日特惠、Prime 宝库和商城促销。"""

from __future__ import annotations

import re

from .. import drops, i18n
from ..display_values import relic_asset_name
from ..game_terms import language_term, term
from ..ui_messages import ui

from .items import item_name, item_name_opt
from .language import _prettify
from .nodes import _node_name, planet_name
from .times import _current_entry, _fmt_left, _iso, _iso_of, _ms, _oid


def _parse_void_trader(entry: dict, now_ms: int) -> dict:
    act, exp = _ms(entry.get("Activation")), _ms(entry.get("Expiry"))
    if act is None or exp is None or act >= exp:
        return {}
    active = act <= now_ms < exp
    inventory = []
    for it in entry.get("Manifest") or []:
        # 商品名要走 item_name()（含官方简中物品表），只用 language_text() 会
        # 整列落成英文。
        #
        # ★★ 字段名以 **DE 官方 worldState.php 实测**为准（2026-09-18）：
        #    ``ItemType / PrimePrice / RegularPrice``。原来按 warframestat.us
        #    的字段名（StoreItem / ItemPrice / CreditPrice）读 —— DE 源里根本
        #    没有这些键，整卡落成「? 杜卡德 ? 现金」。这里保留旧键做兜底，
        #    万一哪天切回 warframestat 源也不至于再坏一次。
        # ★ 2026-10-16：路径原样留档，供当期货单按**商品类别**分组排版
        #   （core/baro.py::group_of_store 判定，render 的行首彩色芯片）。
        #   之前这里读完就丢，货单只能按 DE 的原始混杂顺序两列排（玩家反馈
        #   「同种类的商品放一块」就没数据基础）。缺键时留空串 = 归「其他」。
        store = it.get("ItemType") or it.get("StoreItem", "")
        inventory.append(
            {
                "item": item_name(store),
                "ducats": it.get("PrimePrice", it.get("ItemPrice", "?")),
                "credits": it.get("RegularPrice", it.get("CreditPrice", "?")),
                "store": store,
            }
        )
    character = entry.get("Character") or ""
    if "Baro" in character or "Teel" in character:
        # DE 源给的是「Baro'Ki Teel」（官方拼写彩蛋），统一成常用名
        character = "Baro Ki'Teer"
    if i18n.uses_tc_pack():
        character = language_term("/Lotus/Language/G1Quests/VoidTraderName").text
    return {
        "id": _oid(entry.get("_id")),
        "character": character,
        "location": _node_name(entry.get("Node", "")),
        "activation": _iso(act),
        "expiry": _iso(exp),
        "active": active,
        "inventory": inventory,
    }


def _parse_daily_deals(raw: dict) -> list[dict]:
    out = []
    for d in raw.get("DailyDeals") or []:
        # ★ 用 item_name() 而不是 language_text()。
        #   language_text() 只查**英文**表（languages.json），而不少商店商品
        #   （聚焦晶体、增幅器等）的官方简中在**物品名表** name_zh.json 里，
        #   两者 key 段也不同（`/StoreItems/Upgrades/...` vs `/upgrades/...`）。
        #   维护者 2026-09-17 反馈的「Greater Zenurik Lens 没汉化」就是
        #   这条路径只走英文表导致的 —— item_name() 会按
        #   中文词库 → 英文名 → 路径美化 逐级回退，并自动剥离 /StoreItems。
        out.append(
            {
                "item": item_name(d.get("StoreItem", "")),
                "originalPrice": d.get("OriginalPrice"),
                "salePrice": d.get("SalePrice"),
                "discount": d.get("Discount"),
                "total": d.get("AmountTotal"),
                "sold": d.get("AmountSold"),
                "expiry": _iso_of(d, "Expiry"),
            }
        )
    return out


def _vault_kind(path: str) -> str:
    """Prime 出库条目的类别 —— 供「出库」指令分组用。

    依据 DE 资产路径段判断，比按显示名猜可靠：
      ``/Powersuits/``   战甲
      ``/Weapons/``      武器（主 / 副 / 近战）
      ``sentinel``       守护与守护武器
      ``/Projections/``  遗物
      ``/Packages/``     组合包 / 饰品套装
      其他有效资产路径    飞船装饰（摇头娃娃）、披饰等
      缺失或无效路径      身份待确认
    """
    if not re.fullmatch(r"/Lotus(?:/[\w-][\w.-]*)+", path, re.IGNORECASE):
        return "unknown"
    p = path.lower()
    if "/powersuits/" in p:
        return "frame"
    if "/weapons/" in p:
        return "weapon"
    if "sentinel" in p:
        return "sentinel"
    if "/projections/" in p:
        return "relic"
    if "/packages/" in p:
        return "pack"
    return "other"


def _parse_prime_vault(raw: dict, now_ms: int) -> dict:
    """御品阿耶精华 / Prime 重生（Varzia 商店）。

    ``Manifest`` = 本期在售，``EvergreenManifest`` = 常驻。
    条目价格字段有 ``PrimePrice``（御品阿耶）与 ``RegularPrice``（普通阿耶）两种，
    **都可能缺省**（遗物类条目就没有 PrimePrice）——旧实现 price 为空时只写
    「阿耶精华」不带数量，看起来像少了数据；这里统一兜底为 1。
    组合包（``MPV*SinglePack``）之前因为查不到名字被整条丢弃，
    现在经 ``_prime_pack_name`` 补齐（见该函数）。
    """
    unnamed: list[str] = []

    def _rows(src: list) -> list[dict]:
        out = []
        for it in src or []:
            it = it if isinstance(it, dict) else {}
            raw_path = it.get("ItemType")
            path = raw_path.strip() if isinstance(raw_path, str) else ""
            kind = _vault_kind(path)
            relic = drops.relic_asset_identity(path) if kind == "relic" else {}
            if relic:
                nm = relic_asset_name(relic["era"], relic["category"])
            elif kind == "relic":
                nm = term(path, "name").text
            elif kind == "unknown":
                nm = None
            else:
                nm = item_name_opt(path)
            if not nm:
                # ★ 2026-10-11：词表没有的条目（如新组合包 MPVProteaPrimeSinglePack —— DE 简中
                #   词表与 browse.wf 镜像都还没有 PrimePacks/MPVProteaSinglePackName）**不再丢弃**：
                #   用路径美化名 +「（未收录）」显示，并计数给卡面注脚（旧写法 continue
                #   让 2026-10-11 实测 9 件（本期 2 + 常驻 7）静默消失，可兑换总数少算）。
                nm = (
                    ui("term.missing")
                    if kind in {"relic", "unknown"}
                    else ui("resurgence.unlisted", name=_prettify(path))
                )
                unnamed.append(nm)
            price = it.get("PrimePrice")
            prime = True
            if price is None:
                price = it.get("RegularPrice")
                prime = price is None  # 两种价格都没有 -> 默认 1 御品阿耶
            out.append(
                {
                    "name": nm,
                    "path": path,
                    "kind": kind,
                    **({"relic_key": None, **relic} if kind == "relic" else {}),
                    "prime": int(price if price is not None else 1),
                    "prime_currency": prime,
                }
            )
        return out

    visits = raw.get("PrimeVaultTraders") or []
    pv = _current_entry(visits, now_ms)
    if not pv:
        previous = max(
            (
                row
                for row in visits
                if isinstance(row, dict)
                and (end := _ms(row.get("Expiry"))) is not None
                and end <= now_ms
            ),
            key=lambda row: _ms(row["Expiry"]),
            default={},
        )
        evergreen = _rows(previous.get("EvergreenManifest"))
        return {"items": [], "evergreen": evergreen, "unnamed": unnamed} if evergreen else {}
    manifest = pv.get("Manifest")
    if not isinstance(manifest, list):
        raise ValueError("DE 阿耶货单缺失或格式错误")
    items = _rows(manifest)
    evergreen = _rows(pv.get("EvergreenManifest"))
    # —— 下一期 ——
    # ★ 坑：``ScheduleInfo`` 是**历史 + 未来的完整排期表**（实测 55 条，
    #   最早可追到 2022-11），而**当前期自己也在里面**、且它的 Expiry 同样是
    #   未来时间。旧实现取「第一个 Expiry > now 的条目」，取到的正是当前期，
    #   于是卡片上「下一期」显示的就是本期数据（维护者 2026-09-17 反馈）。
    #   正解：把未来条目按 Expiry 升序排，**跳过与顶层 Expiry 相同的那条**
    #   （= 当前期），再取第一条才是真正的下一期；它的开启时间就是当前期结束。
    cur_exp = _ms(pv.get("Expiry"))
    upcoming = sorted(
        (
            (exp, row)
            for row in pv.get("ScheduleInfo") or []
            if isinstance(row, dict)
            and (exp := _ms(row.get("Expiry"))) is not None
            and exp > max(now_ms, cur_exp or now_ms)
        ),
        key=lambda t: t[0],
    )
    nxt, nxt_exp, placeholder = "", None, False
    for exp, s in upcoming:
        if exp != upcoming[0][0]:
            break
        name = item_name_opt(s.get("FeaturedItem") or "") or ""
        if not name:
            # 有排期条目、但 DE 没写内容（实测下一条的 FeaturedItem 是空串）
            placeholder = True
            continue
        nxt, nxt_exp = name, cur_exp or exp
        break
    end = _ms(pv.get("Expiry"))
    return {
        "expiry": _iso(end),
        "timeLeft": _fmt_left((end or now_ms) - now_ms),
        "items": items,
        "evergreen": evergreen,
        "next": nxt,
        "next_expiry": _iso(nxt_exp) if nxt_exp else "",
        "next_left": _fmt_left(nxt_exp - now_ms) if nxt_exp else "",
        # 「有下一轮排期但 DE 未公布内容」与「完全没有下一期数据」是两回事：
        # 前者还能告诉用户下一轮何时开启，后者只能说数据没下发。
        "next_unannounced": bool(not nxt and placeholder),
        "next_open": _iso(cur_exp) if cur_exp else "",
        "unnamed": unnamed,
    }


def _parse_clan_rewards(raw: dict, now_ms: int) -> list[dict]:
    """每周氏族组队奖励加成（按区域）。"""
    out = []
    for w in raw.get("WeeklyVaultBonusRewards") or []:
        raw_region = (w.get("BonusRegion") or "").rsplit("/", 1)[-1]
        rws = []
        for r in w.get("Rewards") or []:
            rws.append(
                {
                    "points": r.get("PointThreshold"),
                    "name": item_name(r.get("Reward", "")),
                    "count": r.get("ItemCount"),
                }
            )
        out.append(
            {
                "week": w.get("WeekCount"),
                "region": planet_name(raw_region) or "?",
                "rewards": rws,
            }
        )
    return out


def _parse_flash_sales(raw: dict, now_ms: int) -> list[dict]:
    """游戏内商店在售礼包。"""
    out = []
    for s in raw.get("FlashSales") or []:
        if not s.get("ShowInMarket"):
            continue
        end = _ms(s.get("EndDate"))
        out.append(
            {
                "name": item_name(s.get("TypeName", "")),
                "start": _iso(_ms(s.get("StartDate"))),
                "end": _iso(end),
                "timeLeft": _fmt_left((end or now_ms) - now_ms),
                "_endMs": end or 0,
            }
        )
    # ★ 2026-10-11：按**到期时间戳**排序（旧写法按 timeLeft 字符串排：
    #   "1000h …" < "23h …" < "9m …"，顺序与剩余时间无关）
    out.sort(key=lambda x: x["_endMs"] or float("inf"))
    return out
