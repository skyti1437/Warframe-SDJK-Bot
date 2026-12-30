"""遗物开取、部件查询与刷取路线。"""


def messages() -> dict[str, tuple[str, str]]:
    return {
        "relic.title": ("遗物：{relic}", "Relic: {relic}"),
        "relic.empty": ("未找到该遗物的奖励数据", "No reward data found for this relic"),
        "relic.slots": ("三槽位奖励", "Three Reward Slots"),
        "relic.rarity": ("稀有度", "Rarity"),
        "relic.reward": ("奖励", "Reward"),
        "relic.ducats": ("杜卡德", "Ducats"),
        "relic.plat": ("白金", "Plat"),
        "relic.ratio": ("杜/p", "D/p"),
        "relic.chance": ("概率", "Chance"),
        "relic_list.all": (
            "遗物列表：当前可掉落 {droppable}，已入库 {vaulted}",
            "Relic List: {droppable} droppable, {vaulted} vaulted",
        ),
        "relic_list.tier": (
            "遗物列表：{tier}（{count} 把）",
            "Relic List: {tier} ({count} relics)",
        ),
        "relic_list.tier_one": (
            "遗物列表：{tier}（{count} 把）",
            "Relic List: {tier} ({count} relic)",
        ),
        "relic_list.unvaulted": (
            "遗物出库（当前可掉落）",
            "Relics Leaving the Vault (currently droppable)",
        ),
        "relic_list.vaulted": (
            "遗物入库（已入库、不可刷取）",
            "Relics Entering the Vault (vaulted, not farmable)",
        ),
        "relic_list.page": (
            "{title}（第{page}/{pages}页，共{total}个）",
            "{title} (Page {page}/{pages}, {total} total)",
        ),
        "relic_list.group": ("{tier}（{count}）", "{tier} ({count})"),
        "relic.lookup_required": ("没有写遗物名或部件名", "No relic or part name given"),
        "relic.lookup_title": ("遗物查询", "Relic Lookup"),
        "relic.exchange_uncertain": (
            "阿耶在售状态待确认：{count} 把",
            "Varzia availability unconfirmed: {count} relics",
        ),
        "relic.state_droppable": (
            "该遗物当前可掉落（出库中）",
            "This relic is currently droppable (unvaulted)",
        ),
        "relic.state_exchange": (
            "该遗物可在阿耶商店兑换（当前可获取）",
            "This relic can be exchanged at Varzia (currently obtainable)",
        ),
        "relic.state_special": (
            "特殊渠道获取（见来源说明）",
            "Special channels (see source notes)",
        ),
        "relic.state_event": (
            "仅见于活动掉落表（以活动开放情况为准）",
            "Only seen in event drop tables (depends on whether the event is live)",
        ),
        "relic.state_tier_unlisted": (
            "该档位不在官方任务掉落表（新档位/特殊渠道）",
            "This tier is not in the official mission drop table (new tier / special channels)",
        ),
        "relic.state_vaulted": (
            "该遗物已入库，当前不可刷取",
            "This relic is vaulted and cannot be farmed right now",
        ),
        "relic.sources": ("获取来源", "Sources"),
        "relic.sources_more": (
            "※ 另有 {value_1} {value_2}处来源未列出",
            "※ {value_1} more source{value_2} not shown",
        ),
        "relic.lookup_not_found": ("未找到「{q_raw}」", 'Not found: "{q_raw}"'),
        "relic.lookup_retry": ("照候选或用法改写后重发", "Resend using a suggestion or the usage"),
        "relic.lookup_suggestions": ("你是不是想找", "Did you mean"),
        "relic.status": ("状态：{status}", "Status: {status}"),
        "relic.valuation_legend": (
            "※ 杜=杜卡德\u3000p=白金\u3000杜/p=每白金换到的杜卡德（越高越值）；价格来自 warframe.market 杜卡德计算器同源数据（近 1 小时）",
            "※ p = Platinum\u3000D/p = Ducats per Platinum (higher is better); prices come from the same data as the warframe.market Ducat calculator (last hour)",
        ),
        "relic_open.hard": ("钢铁", "Steel Path"),
        "relic_open.endless": ("无尽", "Endless"),
        "relic_open.quick": ("速刷", "Quick"),
        "relic_open.drops": (
            "◆ 各类裂隙可开的任务掉落遗物：",
            "◆ Mission-drop relics by tier: ",
        ),
        "relic_open.tier_count": ("{v1} {v2} 种", "{v1} {v2}"),
        "relic_open.summary": (
            "◆ 可开场次：{v1} 场｜无尽 {v2} 场｜速刷 {v3} 场｜九重天 {v4} 场",
            "◆ Crackable fissures: {v1}｜Endless {v2}｜Quick {v3}｜Void Storms {v4}",
        ),
        "relic_open.list": ("◆ 裂隙列表（按纪元排序）", "◆ Fissure List (sorted by era)"),
        "relic_open.columns": (
            "　纪元　类型　节点　派系　标记",
            "　Era　Type　Node　Faction　Tags",
        ),
        "relic_open.storms": ("◆ 九重天裂隙（航道星舰）", "◆ Void Storm Fissures (Railjack)"),
        "relic_open.empty": (
            "◆ 结果：当前条件下没有可开的裂隙",
            "◆ Result: no crackable fissures under the current filters",
        ),
        "relic_open.order_note": (
            "※ 按纪元排序（古纪→前纪→中纪→后纪→安魂→全能），同纪元无尽在前；[无尽] = 每轮能换一把遗物接着开，第 5 / 10 轮还送遗物；[速刷] = 捕获 / 歼灭 / 破坏 / 救援 / 间谍，只开一两把时挑它",
            "※ Sorted by era (Lith → Meso → Neo → Axi → Requiem → Omnia), endless first within an era; [Endless] = crack a new relic every rotation, bonus relics at rounds 5 / 10; [Quick] = Capture / Exterminate / Sabotage / Rescue / Spy, for just one or two",
        ),
        "relic_open.storm_note": (
            "※ [九重天]：做完可在导航台直接接下一场，不用回船坞，结算还多一份奖励；同纪元按 地球 / 土星前哨战（全程太空最快）→ 其它格里尼尔 → Corpus 星域（要登舰，慢）排",
            "※ [Void Storms]: start the next one from the navigation console without docking, plus an extra reward; within an era: Earth / Saturn Proxima Skirmish (fastest, all in space) → other Grineer → Corpus Proxima (needs boarding, slow)",
        ),
        "relic_open.limit": (
            "※ 共 {v1} 场，本卡只列前 {v2} 场（按上面口径排序）",
            "※ {v1} total; this card lists the first {v2} (sorted as above)",
        ),
        "relic_open.filters_separator": ("，", ", "),
        "parts.title": ("部件出处：{v1}", "Part Sources: {v1}"),
        "parts.empty": ("未找到该部件的遗物出处", "No relic sources found for this part"),
        "parts.summary": ("◆ 可获取：{v1} 把｜已入库 {v2} 把", "◆ Obtainable: {v1}｜Vaulted {v2}"),
        "parts.unconfirmed_count": ("｜待确认 {v1}", "｜Unconfirmed {v1}"),
        "parts.relic_sources": ("◆ 遗物出处", "◆ Relic Sources"),
        "parts.more_droppable": (
            "※ 还有 {v1} 把未列出（其中 {v2} 把现在就能掉落）",
            "※ {v1} more not shown ({v2} of them droppable right now)",
        ),
        "parts.more": ("※ 还有 {v1} 把未列出", "※ {v1} more not shown"),
        "parts.more_vaulted": (
            "※ 另有 {v1} 把已入库遗物未展开",
            "※ {v1} more vaulted relics not shown",
        ),
        "parts.vaulted_note": (
            "※ 这些遗物都已入库，当前任务里刷不到；可留意阿耶兑换或等 DE 重新出库",
            "※ All of these relics are vaulted and cannot be farmed right now; watch for Varzia redemptions or wait for DE to unvault them",
        ),
        "parts.drops_note": (
            "※ 能掉落的是 {v1}，用「遗物 名称」可看具体出处",
            '※ Droppable: {v1}; use "relic <name>" for exact sources',
        ),
        "parts.shop_only": (
            "※ 可获取的那几把只在阿耶商店出售，任务里刷不到",
            "※ The obtainable ones are only sold in Varzia's shop and cannot be farmed in missions",
        ),
        "farm.title": ("刷取规划：{v1}", "Farming Plan: {v1}"),
        "farm.plan_title": ("刷取规划", "Farming Plan"),
        "farm.unconfirmed_count": ("｜待确认 {v1}", "｜Unconfirmed {v1}"),
        "farm.parts": ("◆ 部件与遗物", "◆ Parts and Relics"),
        "farm.parts_columns": ("　部件　遗物　槽位　状态", "　Part　Relic　Slot　Status"),
        "farm.more_relics": ("（另 {v1} 把）", " (+{v1} more)"),
        "farm.relic_sources": ("◆ 遗物去哪刷", "◆ Where to Farm the Relics"),
        "farm.sources_columns": (
            "　遗物　部件　推荐刷取点　几率",
            "　Relic　Part　Best Spot　Chance",
        ),
        "farm.no_mission": ("无常规任务出处", "No regular mission"),
        "farm.rotation": ("{v1}轮 ", "Rot {v1} "),
        "farm.fissures_unavailable": (
            "◆ 现在能开的裂隙（{v1}）：裂隙数据暂时取不到，稍后再查",
            "◆ Open fissures ({v1}): fissure data is unavailable right now, try again later",
        ),
        "farm.fissure_columns": ("　纪元　类型　节点　标记　剩余", "　Era　Type　Node　Tags　Left"),
        "farm.active_fissures": ("◆ 现在能开的裂隙（{v1}）", "◆ Open Fissures ({v1})"),
        "farm.endless_note": (
            "※ 无尽 = 每轮能换一把遗物接着开，第 5 / 10 轮还送随机遗物，同纪元排前；速刷 = 只开一两把时挑它",
            "※ Endless fissures first within each era: crack a new relic every rotation, bonus relics at rounds 5 / 10; pick Quick ones for just one or two",
        ),
        "farm.active_storms": ("◆ 九重天裂隙（{v1}）", "◆ Void Storm Fissures ({v1})"),
        "farm.storm_note": (
            "※ 九重天：做完可在导航台直接接下一场，结算还多一份奖励；首选地球 / 土星前哨战（全程太空最快），Corpus 星域要登舰，慢，排最后",
            "※ Void Storms: start the next one from the navigation console, plus an extra reward; Earth / Saturn Proxima Skirmishes are fastest (all in space), Corpus Proxima ones need boarding and come last",
        ),
        "farm.more_fissures": (
            "※ 另有 {v1} 场未列出，发「开核桃」看全部",
            '※ {v1} more not shown; send "openrelic" for all',
        ),
        "farm.vaulted_parts_trade": (
            "※ 已入库的部件任务里刷不到，只能交易：例如「wm {v1}」",
            '※ Vaulted parts cannot be farmed, only traded: e.g. "wm {v1}"',
        ),
        "farm.set_vaulted": (
            "※ 整套都已入库：留意阿耶轮换，或等 DE 重新出库",
            "※ The whole set is vaulted: watch Varzia's rotation or wait for DE to unvault it",
        ),
        "farm.shop_note": (
            "※ 仅阿耶兑换：在阿耶商店用阿耶精华兑换遗物，换到后同样进对应纪元的裂隙开",
            "※ Varzia only: trade Aya for the relic at Varzia, then crack it in a fissure of its era",
        ),
        "farm.sources_note": (
            "※ 刷取点按单次奖励几率排序（耐久任务的 B/C 轮按半数计）；建议遗物优先选部件在常见槽的",
            "※ Spots are ranked by per-reward chance (endless B/C rotations count half); relics with the part in a Common slot are preferred",
        ),
        "reward.credits": ("{amount} 现金", "{amount} Credits"),
        "relic.other_tier": ("其他", "Other"),
        "parts.column_relic": ("遗物", "Relic"),
        "parts.column_slot": ("槽位", "Slot"),
        "parts.column_status": ("状态", "Status"),
        "parts.rarity_slot": ("{rarity}槽", "{rarity} slot"),
        "parts.state_drop": ("可掉落", "Droppable"),
        "parts.state_varzia": ("仅阿耶兑换", "Varzia only"),
        "parts.state_vaulted": ("已入库", "Vaulted"),
        "parts.state_unknown": ("阿耶在售状态待确认", "Varzia availability unconfirmed"),
        "relic.rarity_common": ("常见", "Common"),
        "relic.rarity_uncommon": ("罕见", "Uncommon"),
        "relic.rarity_rare": ("稀有", "Rare"),
        "relic.rarity_legendary": ("传说", "Legendary"),
        "farm.summary_one": (
            "◆ 结论：{total} 个部件｜可刷 {drop}｜仅阿耶 {shop}｜已入库 {vaulted}",
            "◆ Summary: {total} part｜Farmable {drop}｜Varzia only {shop}｜Vaulted {vaulted}",
        ),
        "farm.summary": (
            "◆ 结论：{total} 个部件｜可刷 {drop}｜仅阿耶 {shop}｜已入库 {vaulted}",
            "◆ Summary: {total} parts｜Farmable {drop}｜Varzia only {shop}｜Vaulted {vaulted}",
        ),
        "farm.crack_one": (
            "◆ 建议开：{relics}（{count} 把覆盖全部可刷部件）",
            "◆ Crack: {relics} ({count} relic covers every farmable part)",
        ),
        "farm.crack": (
            "◆ 建议开：{relics}（{count} 把覆盖全部可刷部件）",
            "◆ Crack: {relics} ({count} relics cover every farmable part)",
        ),
        "farm.other_sources": (
            "※ 其它出处发「遗物 {relic}」查看",
            '※ For other sources send "relic {relic}"',
        ),
        "relic_open.title": ("开核桃建议（共{count}场）", "Crack Relics Tips ({count} total)"),
        "relic_open.filter": ("　筛选：{filters}", "　Filter: {filters}"),
        "relic.varzia_unknown": ("阿耶在售状态待确认", "Varzia availability unconfirmed"),
        "relic.lookup_fix": (
            "按用法重发，例如「遗物 后纪A2」",
            'Resend using the usage, e.g. "relic Axi A2"',
        ),
        "relic.usage_text": (
            "遗物 后纪A2（查奖励）｜ 遗物 绝路 枪机（部件反查出处）｜ 遗物 出库（当前可掉落）｜ 遗物 入库（已入库、不可刷取）",
            "relic Axi A2 (rewards) | parts Rubico Prime Barrel (part sources) | relic unvaulted (currently droppable) | relic vaulted (vaulted, not farmable)",
        ),
        "relic.sources_only": ("仅 {locations}", "Only {locations}"),
        "relic.source_rotation": (
            "{location}（{rotations}轮）",
            "{location} (Rotation {rotations})",
        ),
        "relic.varzia_only": ("仅阿耶兑换", "Varzia only"),
        "relic_open.unknown_filter": (
            "未识别的遗物或筛选词「{name}」",
            'Unknown relic or filter "{name}"',
        ),
        "relic_open.unknown_filter_fix": (
            "可写遗物名、纪元、速刷、无尽、已入库或未入库",
            "Use a relic name, era, quick, endless, vaulted or unvaulted",
        ),
        "relic_open.tips_title": ("开核桃建议", "Crack Relics Tips"),
        "relic_open.filter_quick": ("速刷", "Quick"),
        "relic_open.filter_endless": ("无尽", "Endless"),
        "relic_open.filter_unvaulted": ("未入库", "Unvaulted"),
        "relic_open.filter_vaulted": ("已入库", "Vaulted"),
        "farm.usage_text": (
            "刷 Wisp Prime（整套规划）｜ 刷 圣英prime 枪管（只看某个部件）｜ 刷 水晶p",
            "farm Wisp Prime (whole set) | farm Afentis Prime Barrel (one part) | farm Citrine Prime",
        ),
        "farm.no_item": ("没有写要刷的物品", "No item given"),
        "farm.no_item_fix": (
            "按用法重发，例如「刷 Wisp Prime」",
            'Resend using the usage, e.g. "farm Wisp Prime"',
        ),
        "farm.not_found": ("未找到「{query}」的遗物部件", 'No relic parts found for "{query}"'),
        "farm.not_found_fix": (
            "「刷」只查遗物里出的 Prime 部件；照候选或用法改写后重发",
            '"farm" only covers Prime parts from relics; resend using a suggestion or the usage',
        ),
        "farm.part_missing": ("{item} 没有「{part}」这个部件", '{item} has no "{part}" part'),
        "farm.part_missing_fix": (
            "去掉部件词或换成下面的部件后重发",
            "Drop the part word or pick one of the parts below",
        ),
        "farm.available_parts": ("可选部件", "Parts"),
        "relic_list.empty": ("没有可展示的遗物", "No relics to show"),
        "relic_list.tag_droppable": ("可掉落", "Droppable"),
        "relic_list.tag_vaulted": ("已入库", "Vaulted"),
        "relic_list.sources_total": ("（共 {total} 处）", " ({total} total)"),
        "relic_list.drops_line": (
            "\u3000\u3000掉落位置：{sources}{tail}",
            "\u3000\u3000Drops: {sources}{tail}",
        ),
        "relic_list.drops_vaulted": (
            "\u3000\u3000掉落位置：已入库，当前不在任何掉落池中",
            "\u3000\u3000Drops: Vaulted, not in any drop pool right now",
        ),
        "relic_list.page_footer": (
            "※ 第{page}/{pages}页，共{total}个；加 -2 / -3 翻页",
            "※ (Page {page}/{pages}, {total} total) add -2 / -3 to flip pages",
        ),
        "relic_list.vault_legend": (
            "※ 出库=可掉落，入库=不可刷取；判定依据是 DE 官方掉落池",
            "※ Unvaulted = droppable, Vaulted = not farmable; based on DE's official drop pools",
        ),
        "relic_list.summary_one": ("◆ 共 {total} 个：{summary}", "◆ {total} relic: {summary}"),
        "relic_list.summary_many": ("◆ 共 {total} 个：{summary}", "◆ {total} relics: {summary}"),
        "relic_list.special_item": ("{names}（{reason}）", "{names} ({reason})"),
        "relic_list.special_channels": (
            "\u3000特殊渠道：{items}",
            "\u3000Special channels: {items}",
        ),
        "relic_list.suggested_farming": ("\u3000推荐刷取：", "\u3000Suggested farming: "),
        "relic_list.tier_page_footer": (
            "※ 第{page}/{pages}页，加 -2 / -3 翻页；查某个遗物的奖励与出处用「遗物 名称」",
            '※ (Page {page}/{pages}) add -2 / -3 to flip pages; send "relic <name>" for a relic\'s rewards and sources',
        ),
        "parts.suggested_farming": ("※ 推荐刷取（{tier}）：", "※ Suggested farming ({tier}): "),
        "farm.no_open_fissures": (
            "◆ 现在能开的裂隙（{tiers}）：当前没有，可用「蹲 裂隙 {first_tier}」等它刷出来",
            '◆ Open fissures ({tiers}): none right now; use "sub fissure {first_tier}" to get notified',
        ),
    }
