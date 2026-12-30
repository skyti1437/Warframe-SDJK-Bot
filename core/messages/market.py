"""交易、走势与杜卡德。"""


def messages() -> dict[str, tuple[str, str]]:
    return {
        "market.whisper": (
            "快捷回复（复制后游戏内粘贴）：",
            "Quick replies (copy and paste in game):",
        ),
        "market.parts": ("部件参考价", "Part Prices"),
        "market.part": ("部件", "Part"),
        "market.sell": ("在售", "Selling"),
        "market.buy": ("收购", "Buying"),
        "market.no_orders": ("暂无挂单", "No orders"),
        "market.status.ingame": ("游戏在线", "In Game"),
        "market.status.online": ("网页在线", "Web Online"),
        "market.status.offline": ("离线", "Offline"),
        "market.sort.ascending": ("升序", "ascending"),
        "market.sort.descending": ("降序", "descending"),
        "market.orders.title.buy": (
            "{item} 收购单（第{page}/{pages}页，共{total}条）",
            "{item} Buy Orders (Page {page}/{pages}, {total} total)",
        ),
        "market.orders.title.sell": (
            "{item} 在售单（第{page}/{pages}页，共{total}条）",
            "{item} Sell Orders (Page {page}/{pages}, {total} total)",
        ),
        "market.orders.sort_note": (
            "※ 状态顺序：游戏在线 → 网页在线 → 离线，同档按价格{direction}",
            "※ Status: In Game → Web Online → Offline, then price {direction}",
        ),
        "market.orders.buyer": ("买家", "Buyer"),
        "market.orders.seller": ("卖家", "Seller"),
        "market.orders.empty.buy": (
            "◆ 原因：没有符合条件的收购单",
            "◆ Reason: No matching buy orders",
        ),
        "market.orders.empty.sell": (
            "◆ 原因：没有符合条件的在售单",
            "◆ Reason: No matching sell orders",
        ),
        "market.orders.adjust_filters": (
            "※ ⚠ 怎么改：去掉品级 / 数量 / 精炼等筛选词重发；或换一个名称写法",
            "※ ⚠ Fix: drop the rank / quantity / refinement filters and resend, or try another spelling of the name",
        ),
        "market.orders.offline_suffix": ("（离线）", " (Offline)"),
        "market.orders.online_median": ("｜在线中位 {median}p", "｜Online median {median}p"),
        "market.orders.online_count": (
            "在线合计 {online} 单（共 {total} 单）",
            "{online} online ({total} total)",
        ),
        "market.orders.best.buy": ("◆ 最高价：{value}", "◆ Highest price: {value}"),
        "market.orders.best.sell": ("◆ 最低价：{value}", "◆ Lowest price: {value}"),
        "market.orders.rank_value": ("{rank}级", "Rank {rank}"),
        "market.orders.section.buy": ("◆ {state}收购单{detail}", "◆ {state} Buy Orders{detail}"),
        "market.orders.section.sell": ("◆ {state}卖单{detail}", "◆ {state} Sell Orders{detail}"),
        "market.orders.details.price": ("（价格{direction}）", " (price {direction})"),
        "market.orders.details.online": (
            "（在线优先，价格{direction}）",
            " (online first, price {direction})",
        ),
        "market.orders.quantity": ("数量", "Qty"),
        "market.orders.rank": ("等级", "Rank"),
        "market.orders.refine": ("档位", "Refine"),
        "market.orders.status": ("状态", "Status"),
        "market.orders.price_header": ("\u3000价格", "\u3000Price"),
        "market.orders.seller_header": ("\u3000{side}\u3000信誉", "\u3000{side}\u3000Rep"),
        "market.orders.reputation": ("信{count}", "Rep {count}"),
        "market.orders.source_hint": (" · 加 -r 生成游戏密语", " · add -r to generate a whisper"),
        "market.offline": ("离线", "Offline"),
        "market.status": ("状态", "Status"),
        "market.rank": ("等级", "Rank"),
        "trend.title": ("{name} 价格趋势", "{name} Price Trend"),
        "trend.empty": (
            "◆ 原因：warframe.market 未返回该物品的成交统计",
            "◆ Reason: warframe.market returned no trade stats for this item",
        ),
        "trend.retry": (
            "※ ⚠ 怎么改：该物品可能近期无成交；换个写法重发，或改查「wm 物品名」看挂单",
            '※ ⚠ Fix: the item may have no recent trades; resend with another spelling, or try "wm <item>" to see listings',
        ),
        "trend.trades_48h": (
            "◆ 近 48 小时：{value_1} 笔成交｜中位 {value_2}p",
            "◆ Last 48h: {value_1} trades｜Median {value_2}p",
        ),
        "trend.average_90d": ("｜90 天均价 {value_1}p", "｜90d average {value_1}p"),
        "trend.range": ("区间", "range"),
        "trend.chart_48h": ("48h 中位走势", "48h Median Trend"),
        "trend.chart_90d": ("90d 中位走势", "90d Median Trend"),
        "trend.chart": ("◆ 走势图", "◆ Trend Chart"),
        "trend.peak": (
            "· 峰值成交\u3000{value_1}｜{value_2} 笔｜中位 {value_3}p",
            "· Peak Volume\u3000{value_1}｜{value_2} trades｜Median {value_3}p",
        ),
        "trend.minimum": (
            "· 48h 最低成交\u3000{value_1}p（{value_2}）",
            "· 48h Lowest Trade\u3000{value_1}p ({value_2})",
        ),
        "trend.highlights": ("◆ 成交要点", "◆ Highlights"),
        "trend.source": (
            "※ 数据源：warframe.market 官方成交统计（48 小时逐小时 / 90 天逐日）",
            "※ Source: warframe.market official trade statistics (hourly for 48h / daily for 90 days)",
        ),
        "trend.change_base": (
            "◆ 走势：{arrow}{change}%（最新 {latest}p vs {period}前段均价 {base}p）",
            "◆ Trend: {arrow}{change}% (latest {latest}p vs early {period} average {base}p)",
        ),
        "trend.change_first": (
            "◆ 走势：{arrow}{change}%（最新 {latest}p vs 区间初 {base}p）",
            "◆ Trend: {arrow}{change}% (latest {latest}p vs range start {base}p)",
        ),
        "trend.period_hours": ("48 小时", "48h"),
        "trend.period_days": ("90 天", "90d"),
        "trend.hour": ("%m-%d %H时", "%m-%d %Hh"),
        "trend.footer": ("warframe.market 统计", "warframe.market statistics"),
        "chart.high": ("最高", "High"),
        "chart.low": ("最低", "Low"),
        "chart.latest": ("最新", "Latest"),
        "ducats.unavailable": (
            "◆ 榜单：当前取不到杜卡德榜单（WM tools/ducats 不可用）",
            "◆ Rankings: Ducat rankings unavailable right now (WM tools/ducats unreachable)",
        ),
        "ducats.count": ("◆ 榜单：共 {v1} 件", "◆ Rankings: {v1} parts"),
        "ducats.page": (
            "（第 {v1}/{v2} 页，加 -2 / -3 翻页）",
            " (Page {v1}/{v2}, add -2 / -3 to flip pages)",
        ),
        "ducats.ratio_title": ("◆ 杜/p 排行", "◆ Ducats per Platinum"),
        "ducats.columns": ("　序　部件　杜卡德　白金　杜/p", "　#　Part　Ducats　Plat　D/p"),
        "ducats.row": (
            "· {v1}　{v2}　{v3}杜　{v4}p　{v5}",
            "· {v1}　{v2}　{v3} Ducats　{v4}p　{v5}",
        ),
        "ducats.weighted": ("（加权 {v1}）", " (weighted {v1})"),
        "ducats.ratio_note": (
            "※ 杜/p = 每 1 白金能换到多少杜卡德，越高越值得买来换；数据源 warframe.market/tools/ducats（与官网杜卡德计算器同源）",
            "※ D/p = Ducats you get per 1 Platinum; higher means a better buy-to-convert deal. Source: warframe.market/tools/ducats (same as the official Ducat calculator)",
        ),
        "ducats.ratio_footer": (
            "杜卡德/白金 越高越值得换",
            "Higher Ducats/Platinum is better value",
        ),
        "market.single_part": (
            "※ 单查某个部件：wm 部件名（如 wm 席瓦蓝图）",
            "※ Single part: wm <part name> (e.g. wm Ash Prime Chassis Blueprint)",
        ),
        "ducats.tier_gold": (
            "金垃圾（稀有部件 100 杜卡德）",
            "Gold Parts (Rare parts, 100 Ducats)",
        ),
        "ducats.tier_silver": (
            "银垃圾（非稀有部件 45-65 杜卡德）",
            "Silver Parts (non-Rare parts, 45-65 Ducats)",
        ),
        "ducats.tier_bronze": (
            "铜垃圾（常见部件 15-25 杜卡德）",
            "Bronze Parts (Common parts, 15-25 Ducats)",
        ),
        "market.no_item": ("没有写物品名", "No item name given"),
        "market.no_item_fix": (
            "按 wm 物品名 [部件] … 的格式重发，例如「wm 母牛 蓝图」",
            'Resend as wm <item> [-r], e.g. "wm Mesa Prime Blueprint"',
        ),
        "market.usage_text": (
            "wm 物品名 [部件] [收购|合购a*2,b] [N个] [零级/满级/N级] [完整/优良/无瑕/光辉] [墨染] [-r]",
            "wm <item name> [-r]",
        ),
        "market.parts_label": ("部件", "Parts"),
        "market.parts_help": (
            "蓝图（总图）/ 机体 / 系统 / 头部 / 配件（全部部件比价），如 wm 母牛 蓝图；头部可连写「头」（wm 水晶头 = wm 水晶 头部）",
            "Put the part in the item name, e.g. wm Mesa Prime Blueprint / Chassis / Neuroptics / Systems; for a whole set, send the set name",
        ),
        "market.rank_label": ("品级", "Rank"),
        "market.rank_help": (
            "满级按物品实际满级（赋能 5 级 / 川流不息 5 级 / 生命力 10 级）；精炼档只对遗物，墨染只看墨染 Mod",
            "Max rank follows the item's real max rank (Arcanes 5, Streamline 5, Vitality 10); refinement tiers only apply to relics",
        ),
        "market.price_title": ("wm 查价", "wm Price Check"),
        "market.example_cmd": ("wm 母牛 蓝图", "wm Mesa Prime Blueprint"),
        "market.set_parts_timeout": (
            "WM 套装部件查询超时，请稍后重试",
            "WM set parts request timed out. Try again later",
        ),
        "market.set_parts_unavailable": (
            "WM 套装部件表暂不可用，请稍后重试",
            "WM set parts are unavailable. Try again later",
        ),
        "market.part_missing": (
            "「{name}」没有「{part}」这个部件",
            '"{name}" has no "{part}" part',
        ),
        "market.part_missing_fix": (
            "从可用部件里选一个重发；或发整套看全部：wm {item}",
            "Pick one of the available parts and resend, or send the set to see all: wm {item}",
        ),
        "market.available_parts": ("可用部件", "Available parts"),
        "market.no_refinement_ignored": (
            "该物品没有遗物精炼档，「{word}」已忽略",
            'This item has no relic refinement tiers; "{word}" ignored',
        ),
        "market.refinement_only": ("只看「{word}」档遗物", 'Showing "{word}" relics only'),
        "market.no_atragraph_ignored": (
            "该物品没有墨染 Mod 变体，「墨染」已忽略",
            "This item has no Atragraph variant; Atragraph filter ignored",
        ),
        "market.atragraph_only": ("只看墨染 Mod", "Showing Atragraph mods only"),
        "market.single_part_tip": (
            "※ 想看某个部件的在售/收购单：wm {item} 蓝图（或 机体 / 系统 / 头部）",
            "※ For one part's sell/buy orders, send its full name, e.g. wm {item} Blueprint (or Chassis / Neuroptics / Systems)",
        ),
        "market.no_ranks_ignored": (
            "该物品没有品级，「{word}」已忽略",
            'This item has no ranks; "{word}" ignored',
        ),
        "market.orders_no_rank_ignored": (
            "该物品的挂单没有品级信息，「{word}」已忽略",
            'Listings for this item carry no rank info; "{word}" ignored',
        ),
        "market.max_rank_orders": (
            "只列满级（按挂单最高 {rank} 级）",
            "Max rank only (highest listed: rank {rank})",
        ),
        "market.max_rank_item": ("只列满级（{rank}级）的单", "Max rank only (rank {rank})"),
        "market.rank_only": ("只列 {rank} 级的单", "Rank {rank} listings only"),
        "market.lich_redirect": (
            "「{query}」是玄骸武器（{name}），不在集市物品表里",
            '"{query}" is a Kuva/Tenet weapon ({name}), not in the market item table',
        ),
        "market.lich_redirect_fix": (
            "改用 xh {name}\u3000（支持元素/数值筛选，如 xh {name} 辐射 50）",
            "Use xh {name} instead (auction listings of Kuva / Tenet weapons)",
        ),
        "market.item_not_found": ("没有找到「{query}」", 'No match for "{query}"'),
        "market.suggest_fix": ("照候选改名重发，或换英文名", "Resend using one of the suggestions"),
        "market.not_found_fix": (
            "换英文名重发（或在 core/data/aliases.json 中补词条）",
            "Check the spelling and resend with the item's English name",
        ),
        "market.group_buy_title": ("wm 合购", "wm Group Buy"),
        "market.group_buy_missing": (
            "合购中有物品未找到：{name}",
            "Item in the group buy not found: {name}",
        ),
        "market.group_buy_missing_fix": (
            "检查该名称写法（可换英文名）后重发，或把它从合购单里去掉",
            "Check the spelling and resend, or remove it from the list",
        ),
        "market.group_buy_best": (
            "◆ 最优卖家：{seller}｜覆盖 {covered}/{total} 件｜合计约 {price}p",
            "◆ Best Seller: {seller}｜Covers {covered}/{total} items｜About {price}p total",
        ),
        "market.group_buy_candidates": (
            "◆ 候选卖家（覆盖件数多优先，其次合计价低）",
            "◆ Candidate Sellers (most items covered first, then lowest total)",
        ),
        "market.group_buy_columns": (
            "\u3000卖家\u3000覆盖\u3000合计",
            "\u3000Seller\u3000Covered\u3000Total",
        ),
        "market.group_buy_row": (
            "· {seller}\u3000{covered}/{total} 件\u3000约 {price}p",
            "· {seller}\u3000{covered}/{total} items\u3000about {price}p",
        ),
        "market.group_buy_cap": (
            "※ ⚠ 合购单最多 {limit} 项，超出的 {dropped} 项已忽略",
            "※ ⚠ A group buy holds at most {limit} items; {dropped} extra ignored",
        ),
        "market.group_buy_empty": (
            "暂时没有在线卖家能凑齐合购单",
            "No online seller can cover the whole group buy right now",
        ),
        "market.group_buy_empty_fix": (
            "稍后重试；或减少合购项数、换成单件分开查（wm 物品名）",
            "Try again later, or shorten the list / check items one by one (wm <item>)",
        ),
        "market.group_buy_result_title": (
            "合购最优卖家（同卖家买齐更省事）",
            "Group Buy Best Seller (one seller for everything)",
        ),
        "trend.no_item_fix": (
            "按 趋势 物品名 的格式重发，例如「趋势 膛线」「趋势 绝路Prime」",
            'Resend as trend <item>, e.g. "trend Serration" or "trend Rubico Prime"',
        ),
        "trend.usage_text": ("趋势 物品名（也支持「wm趋势 物品名」）", "trend <item>"),
        "trend.card_title": ("价格趋势", "Price Trend"),
        "market.atragraph_tag": ("墨染", "Atragraph"),
    }
