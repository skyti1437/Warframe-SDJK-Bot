# -*- coding: utf-8 -*-
"""插件文案目录与受信外包的具名模板校验。"""

from __future__ import annotations

import re
from string import Formatter
from types import MappingProxyType

from . import i18n

_MESSAGES = {
    "damage.headshot_profile.no_head": (
        "该敌人没有头部弱点，按身体计",
        "Enemy has no head weak point, using body hits",
    ),
    "damage.headshot_profile.head_enemy": ("该敌人头部 ×{base}", "Enemy head ×{base}"),
    "damage.headshot_profile.humanoid_default": (
        "默认人形头部 ×{base}",
        "Default humanoid head ×{base}",
    ),
    "damage.headshot_profile.weapon_head_override": (
        "武器自带头部倍率 ×{base}，替换敌人头部倍率 ×{part_base}（爆头加成照乘）",
        "Weapon head multiplier ×{base} replaces enemy head ×{part_base} (headshot bonuses still apply)",
    ),
    "damage.headshot_profile.this_faction": ("该派系", "this faction"),
    "damage.type.true": ("真实伤害", "True Damage"),
    "damage.segment.unconfirmed": ("未确认", "Unconfirmed"),
    "damage.evolution.conditional": ("条件效果", "conditional effects"),
    "damage.evolution.form_scoped": ("仅灵化形态生效", "Incarnon form only"),
    "damage.evolution.other": ("其他效果", "other effects"),
    "damage.card_lines.main_segment": ("，主段 {name}", ", main {name}"),
    "damage.card_lines.distance_falloff": ("　距离衰减", "　Falloff"),
    "damage.card_lines.range_falloff": ("　射程衰减", "　Falloff"),
    "damage.card_lines.heat_average_attack": (
        "（持续攻击 {seconds} 秒平均）",
        " (average over {seconds} s of attacking)",
    ),
    "damage.card_lines.heat_average_fire": (
        "（开火 {seconds} 秒平均）",
        " (average over {seconds} s of firing)",
    ),
    "damage.card_lines.heat_stacks_expire": ("（层数分别到期）", " (stacks expire individually)"),
    "scan.card_lines.throw_stack_limit": ("（最多{stacks}层）", " (max {stacks} stacks)"),
    "scan.card_lines.heavy_crit": ("，暴击 {crit}%", ", crit {crit}%"),
    "scan.card_lines.heavy_combo_floor": (
        "，初始连击 {combo} 为下限",
        ", initial combo {combo} is a floor",
    ),
    "scan.card_lines.riven_rank_from_pips": (
        "，等级按豆子 {rank} 级",
        ", rank {rank} from the pips",
    ),
    "scan.panel.reordered": (
        "面板{types}行的数值疑似串行（按库内伤害构成对调后吻合），已纠正",
        "Reordered the {types} rows to match the catalog damage composition",
    ),
    "scan.panel.inconsistent_anchor": (
        "各行反推锚不一致（{low}~{high}），按中位锚 {scale} 补全",
        "Rows imply different scaling ({low}~{high}); used median {scale}",
    ),
    "scan.panel.estimated_types": (
        "面板{types}行未读到（行名被遮挡或漏读），已按库内比例补全 {amounts}",
        "Could not read {types}; estimated from catalog proportions: {amounts}",
    ),
    "scan.panel.unmatched_type": (
        "面板行 {rows} 行名未能归属类型（图标遮挡？），已按库内分布对账",
        "Unidentified damage rows {rows}; checked against the catalog composition",
    ),
    "scan.panel.total_used_as_type": (
        "面板「{type}」行读数 {value} ≈ 总计，疑似误抄总计，该元素按 MOD 推算",
        "The {type} reading {value} is close to the total; inferred it from equipped Mods",
    ),
    "scan.panel.unmodeled_innate_type": (
        "反解出幻影自带{type} {value}（库内/灵化库均无此自带元素）→ 判 0",
        "Inferred innate {type} {value} is absent in both catalog forms; counted as 0",
    ),
    "scan.panel.base_and_evolution": (
        "反推基础 {total} ＝ 库内 {base} ＋ 灵化进化 +{bonus}（与 evolutions 数据吻合，已计入）",
        "Inferred base {total} = catalog base {base} + evolution bonus {bonus}; included",
    ),
    "scan.panel.incarnon_catalog": (
        "灵化形态：基础数值取自灵化库（英文 wiki），MOD 正常叠算，面板校验保持开启",
        "Incarnon base stats from the English wiki; equipped Mods and panel validation still apply",
    ),
    "scan.panel.valence_inferred": (
        "灵化/回响武器：基础数据从面板反推（含回响加成与进化加成，回响为 25-60% 随机值，实际以游戏内为准），MOD 按实际等级正常叠算一次",
        "Base stats inferred from the panel, including valence (25–60%) and evolution bonuses; Mods counted once",
    ),
    "scan.panel.base_inferred": (
        "普通形态（含灵化进化加成）：基础数据从面板反推，MOD 按实际等级正常叠算一次",
        "Base form stats inferred from the panel, including evolution bonuses; Mods counted once",
    ),
    "scan.panel.incarnon_inferred": (
        "灵化形态：基础数据从面板反推（含自带元素与灵化进化加成），MOD 按实际等级正常叠算一次",
        "Incarnon form stats inferred from the panel, including innate elements and evolution bonuses; Mods counted once",
    ),
    "scan.panel.special_inferred": (
        "特殊形态：基础数据从面板反推，MOD 按实际等级正常叠算一次",
        "Special form stats inferred from the panel; Mods counted once",
    ),
    "scan.ocr_echo.green": ("绿", "G"),
    "scan.ocr_echo.red": ("红", "R"),
    "translate.usage": ("用法：translate 查询名称", "Usage: translate <name>"),
    "translate.unavailable": (
        "未找到「{query}」的官方名称对照。",
        "No official name match for {query}.",
    ),
    "term.missing": ("官方名称暂缺", "Official name unavailable"),
    "font.tc_missing": (
        "缺少繁体中文字体，已改用文字。",
        "Traditional Chinese fonts are missing. Showing text.",
    ),
    "font.tc_invalid": (
        "繁体中文字体校验失败，已改用文字。",
        "Traditional Chinese font verification failed. Showing text.",
    ),
    "font.tc_coverage": (
        "卡片无法用繁体中文字体完整绘制，已改用文字。",
        "The fonts could not render the complete card. Showing text.",
    ),
    "market.whisper": ("快捷回复（复制后游戏内粘贴）：", "Quick replies (copy and paste in game):"),
    "preview.reward": (
        "· [{tier}] {relic}　{reward}　{ducats}",
        "· [{tier}] {relic}　{reward}　{ducats}",
    ),
    "preview.ranked": (
        "· [{tier}] {relic}　满级 ★　▲12%　▼3%",
        "· [{tier}] {relic}　Max Rank ★　▲12%　▼3%",
    ),
    "preview.note": (
        "※ 注释面板：数据来自社区实测，仅供参考",
        "※ Notes: Community test data for reference",
    ),
    "preview.warning": ("※ 警示面板：排期表即将到期", "※ Warning: The schedule is about to expire"),
    "preview.footer": ("平台：PC · 来源 外观预览", "Platform: PC · Source: Appearance Preview"),
    "fissure.title": ("虚空裂隙（共{count}条）", "Void Fissures ({count} total)"),
    "fissure.paged": (
        "虚空裂隙（第{page}/{pages}页，共{count}条）",
        "Void Fissures (Page {page}/{pages}, {count} total)",
    ),
    "fissure.empty": (
        "◆ 结果：当前筛选条件下没有进行中的裂隙",
        "◆ Result: No active fissures match the current filters",
    ),
    "fissure.active": ("进行中", "Active"),
    "fissure.next": ("最近到期", "Next to expire"),
    "fissure.list": ("裂隙列表（按纪元排序）", "Fissure List (by tier)"),
    "fissure.tier": ("纪元", "Tier"),
    "fissure.mission": ("类型", "Type"),
    "fissure.node": ("节点", "Node"),
    "fissure.faction": ("派系", "Faction"),
    "fissure.tags": ("标记", "Tags"),
    "card.page_suffix": ("（第{page}/{total}页）", " (Page {page}/{total})"),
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
    "relic_list.tier": ("遗物列表：{tier}（{count} 把）", "Relic List: {tier} ({count} relics)"),
    "relic_list.tier_one": ("遗物列表：{tier}（{count} 把）", "Relic List: {tier} ({count} relic)"),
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
    "bounty.title": ("赏金任务", "Syndicate Bounties"),
    "bounty.task_label": ("任务", "Task"),
    "baro.title": ("虚空商人", "Void Trader"),
    "baro.inventory": ("在售货单", "Items for Sale"),
    "baro.product": ("商品", "Item"),
    "baro.credits": ("现金", "Credits"),
    "market.parts": ("部件参考价", "Part Prices"),
    "market.part": ("部件", "Part"),
    "market.sell": ("在售", "Selling"),
    "market.buy": ("收购", "Buying"),
    "market.no_orders": ("暂无挂单", "No orders"),
    "notice.title": ("提示", "Notice"),
    "notice.reason": ("◆ 原因：{reason}", "◆ Reason: {reason}"),
    "notice.kv": ("◆ {label}：{value}", "◆ {label}: {value}"),
    "notice.fix": ("※ ⚠ 怎么改：{fix}", "※ ⚠ How to fix: {fix}"),
    "subscription.created": (
        "◆ 订阅成功：#{sid}｜{event}｜{duration}",
        "◆ Subscribed: #{sid}｜{event}｜{duration}",
    ),
    "subscription.cancel": (
        "◆ 取消方式：{cancel} · {cancel_event}",
        "◆ To cancel: {cancel} · {cancel_event}",
    ),
    "subscription.heading": ("◆ 订阅内容", "◆ Subscription"),
    "subscription.type": ("· 类型　{event}（{platform}）", "· Type　{event} ({platform})"),
    "subscription.filter": ("· 筛选　{rule}", "· Filter　{rule}"),
    "subscription.duration": ("· 时长　{duration}", "· Duration　{duration}"),
    "subscription.time": ("· 时间　{window}（{zone}）", "· Time　{window} ({zone})"),
    "subscription.queued": (
        "※ 订阅 #{sid} 已加入本群推送队列",
        "※ Subscription #{sid} has been added to this group's push queue",
    ),
    "panel.heading": ("选择面板语言", "Choose panel language"),
    "panel.sync_hint": (
        "首次设置会同步卡片默认语种，之后可在「设置」单独更改。",
        "Initial setup also sets the default card language. You can change it later in Settings.",
    ),
    "panel.save_error": (
        "首次语言设置未保存，请重试。",
        "Could not save the initial language. Try again.",
    ),
    "preview.title": ("外观预览（第{page}/{pages}页）", "Appearance Preview (Page {page}/{pages})"),
    "preview.arbitration": ("◆ 当前仲裁", "◆ Current Arbitration"),
    "preview.node": (
        "◆ 节点：{name}（{system}）　{mission}　{faction}",
        "◆ Node: {name} ({system})　{mission}　{faction}",
    ),
    "preview.time": ("◆ 剩余：{time}", "◆ Time: {time} left"),
    "preview.relics": ("◆ 遗物与部件", "◆ Relics & Parts"),
    "language.updated": (
        "✅ 本会话显示语言已设为{language}，可用 {suffixes} 临时切换",
        "✅ Display language for this chat set to {language}. Use {suffixes} for a one-off switch",
    ),
    "command.disabled_in_group": ("本群已关闭该指令", "This command is disabled in this group"),
    "platform.international": ("国际服", "International"),
    "platform.footer": ("平台：{platform}", "Platform: {platform}"),
    "button.whisper": ("{number}号密语", "Whisper #{number}"),
    "button.previous": ("上一页", "Prev"),
    "button.next": ("下一页", "Next"),
    "button.watch_fissures": ("蹲裂隙", "Watch Fissures"),
    "help.tc_note": (
        "直接发送指令，无需 / 前缀。",
        "Send the command directly without a / prefix.",
    ),
    "help.title": ("{brand} 指令一览", "{brand} Command List"),
    "help.group.general": ("通用", "General"),
    "help.group.world": ("世界状态", "World State"),
    "help.group.shops": ("商店与轮换", "Shops and Rotations"),
    "help.group.reference": ("资料与计算", "Reference and Calculators"),
    "help.group.relics": ("遗物与掉落", "Relics and Drops"),
    "help.group.market": ("市场与价格", "Market and Prices"),
    "help.group.builds": ("配装与词条", "Builds and Traits"),
    "wiki.search_link": ("🔗 wiki 链接：{url}", "🔗 Wiki link: {url}"),
    "language.admin_only": ("⛔ 该指令需要群管理员权限", "⛔ Group admin permission required"),
    "language.usage": (
        "用法：{commands} / .语言 默认（跟随全局设置）",
        "Usage: {commands} / .language default (follow the global setting)",
    ),
    "language.reset": (
        "✅ 本会话语言已恢复跟随全局设置（当前：{language}）",
        "✅ This chat now follows the global language setting (currently: {language})",
    ),
    "language.current": ("当前显示语言：{language}", "Current display language: {language}"),
    "language.follows_default": ("（跟随全局设置）", " (following the global setting)"),
    "language.name.zh": ("中文", "Chinese"),
    "language.name.en": ("英文", "English"),
    "subscription.expired": (
        "⏰ 蹲订阅已到期并结束（{count} 条）：{items}。需要继续请重新发送「蹲 类型 筛选 时长」续订（如：蹲 裂隙 钢铁捕获 永久）。",
        '⏰ Watch subscriptions expired and ended ({count}): {items}. To keep watching, send "watch <type> <filter> <duration>" again (e.g. watch fissures steel capture forever).',
    ),
    "subscription.expired_item": ("#{sid} {event}", "#{sid} {event}"),
    "subscription.expired_rule": ("{item}（{rule}）", "{item} ({rule})"),
    "subscription.none": ("无", "None"),
    "subscription.unknown_event": ("未知事件", "Unknown event"),
    "subscription.cancel_command": ("{command} 取消", "{command} cancel"),
    "subscription.cancel_event_command": ("{command} {event} 取消", "{command} {event} cancel"),
    "subscription.rule.all": ("全部裂隙", "All fissures"),
    "subscription.rule.any": ("全部", "Any"),
    "subscription.rule.or": (" 或 ", " or "),
    "subscription.rule.normal": ("普通", "Normal"),
    "subscription.duration.forever": ("永久", "No time limit"),
    "subscription.duration.once": ("命中一次即取消", "Cancels after the first hit"),
    "subscription.duration.hours": ("{hours} 小时", "{hours}h"),
    "subscription.duration.days": ("{days} 天", "{days}d"),
    "subscription.window.every_day": (
        "每天{hour}点（{hour}:00-{hour}:59）",
        "daily at {hour} ({hour}:00-{hour}:59)",
    ),
    "subscription.window.all_day": ("全天", "All day"),
    "subscription.window.days": ("周{days}", "{days}"),
    "time.ended": ("已结束", "Ended"),
    "time.remaining": ("剩余 {duration}", "{duration} left"),
    "time.starts_in": ("{duration} 后开始", "in {duration}"),
    "time.under_minute": ("不到1分钟", "<1m"),
    "time.minutes": ("{minutes}分钟", "{minutes}m"),
    "time.hours_and_minutes": ("{hours}小时{minutes}分", "{hours}h {minutes}m"),
    "time.days_and_hours": ("{days}天{hours}小时", "{days}d {hours}h"),
    "subscription.window.overnight": ("{start}:00-次日{end}:00", "{start}:00-{end}:00 next day"),
    "subscription.duration.first_limit": (
        "{hours} 小时内命中 {hits} 次即取消（先到为准）",
        "cancels after {hits} hits within {hours} hours (whichever comes first)",
    ),
    "subscription.duration.hits": ("命中 {hits} 次后取消", "cancels after {hits} hits"),
    "subscription.created_title": ("订阅成功（蹲）", "Subscribed (Watch)"),
    "status.admin_only": (
        "⛔ 该指令需要群管理员权限（会列出本群订阅明细）",
        "⛔ Group admin permission required (lists this chat's subscription details)",
    ),
    "status.chat": ("◆ 本群", "◆ This Chat"),
    "status.platform": ("· 默认平台\u3000{platform}", "· Default platform\u3000{platform}"),
    "status.language": ("· 显示语言\u3000{language}", "· Display language\u3000{language}"),
    "status.global": ("（跟随全局）", " (global setting)"),
    "status.push.on": ("· 推送\u3000开", "· Push\u3000On"),
    "status.push.off": ("· 推送\u3000关", "· Push\u3000Off"),
    "status.subscriptions": ("· 蹲订阅\u3000{count} 条", "· Subscriptions\u3000{count}"),
    "status.subscription_details": ("◆ 订阅明细（{zone}）", "◆ Subscription Details ({zone})"),
    "status.no_limit": ("不限时", "no time limit"),
    "status.permanent": ("永久", "permanent"),
    "status.days_hours": ("剩余 {days}天{hours}小时", "{days}d {hours}h left"),
    "status.minutes": ("剩余 {minutes}分钟", "{minutes}m left"),
    "status.hits": ("剩余 {hits}次", "{hits} hit(s) left"),
    "status.once": ("一次", "once"),
    "status.ongoing": ("持续", "ongoing"),
    "status.rule": ("：{rule}", ": {rule}"),
    "status.system": ("◆ 系统", "◆ System"),
    "status.cache": (
        "· 缓存\u3000{size} 项 · 命中率 {rate}%",
        "· Cache\u3000{size} items · hit rate {rate}%",
    ),
    "news.title": ("最近新闻", "Latest News"),
    "news.empty": ("暂无新闻", "No news"),
    "news.count": ("◆ 最近新闻：{count} 条", "◆ Latest news: {count}"),
    "news.list": ("◆ 新闻列表", "◆ News List"),
    "news.community": ("［社区］", "(Community) "),
    "news.unknown_language": ("未提供", "Unspecified"),
    "news.source_language": ("\u3000来源语言：{language}", "\u3000Source language: {language}"),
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
    "market.orders.empty.buy": ("◆ 原因：没有符合条件的收购单", "◆ Reason: No matching buy orders"),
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
    "common.section_separator": ("；", "; "),
    "baro.history_source": ("wiki 历史统计", "wiki visit history stats"),
    "baro.forecast_hint": (
        "※ 想看下期可能卖什么：发「奸商 预测」（基于 wiki 的 {value_1} 次到访统计）",
        '※ Want to know what he may sell next time? Send "baro predict" (based on {value_1} visits recorded on the wiki)',
    ),
    "relic.lookup_required": ("没有写遗物名或部件名", "No relic or part name given"),
    "common.usage": ("用法", "Usage"),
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
    "relic.state_special": ("特殊渠道获取（见来源说明）", "Special channels (see source notes)"),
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
    "common.list_separator": ("、", ", "),
    "cycles.unknown_name": ("周期", "Cycle"),
    "cycles.next_entry": ("{name}（{state}）\u3000{value_4}", "{name} ({state})\u3000{value_4}"),
    "cycles.materials": ("\u3000当前材料：", "\u3000Current materials: "),
    "cycles.title": ("平原时间", "Open World Cycles"),
    "cycles.empty": ("暂无周期数据", "No cycle data"),
    "cycles.next": ("◆ 最先换轮：", "◆ Next change: "),
    "cycles.section": ("◆ 各周期", "◆ Cycles"),
    "timers.weekly_reset": ("· 本周重置\u3000{remaining}", "· Weekly Reset\u3000{remaining}"),
    "timers.title": ("时效总览", "Timers Overview"),
    "timers.empty": ("暂无数据", "No data"),
    "timers.missing_note": (
        "※ 「暂无数据」= 数据源未下发该项计时；到点自动轮换/重置",
        '※ "No data" = the data source did not provide this timer; cycles rotate/reset automatically',
    ),
    "timers.note": (
        "※ 以上为各周期内容的当前剩余时间，到点自动轮换/重置",
        "※ Time left on each cycle above; cycles rotate/reset automatically",
    ),
    "common.data_unavailable": ("数据暂不可用", "Data unavailable"),
    "sortie.boss": ("◆ 首领：", "◆ Boss: "),
    "common.none": ("无", "None"),
    "sortie.stages": ("◆ 三阶段任务", "◆ Three Stages"),
    "sortie.columns": (
        "\u3000阶段\u3000节点\u3000类型\u3000限制",
        "\u3000Stage\u3000Node\u3000Type\u3000Modifier",
    ),
    "archon.weekly_boss": ("◆ 本周执刑官：", "◆ This Week's Archon: "),
    "archon.stage_reward": (
        "◆ 第 3 阶段奖励：{shard}（{color}）",
        "◆ Stage 3 Reward: {shard} ({color})",
    ),
    "archon.modifier": ("限制：{lim}", "Modifier: {lim}"),
    "archon.weekly_note": (
        "※ 无突击式负面限制，3 个阶段按顺序推进；每周首次完成固定给 1 个对应颜色的源力石",
        "※ No Sortie-style modifiers; the 3 stages run in order; the first clear each week always gives 1 shard of the matching color",
    ),
    "archon.level_note": (
        "※ 敌人等级取自 wiki（普通难度）；钢铁之路档 wiki 未列，不作推算",
        "※ Enemy levels are from the wiki (normal difficulty); the wiki lists no Steel Path tier, so none is estimated",
    ),
    "baro.arrived": (
        "◆ 状态：{trader_name} 已抵达 {loc}",
        "◆ Status: {trader_name} has arrived at {loc}",
    ),
    "baro.departs": ("◆ 离开：", "◆ Departs: "),
    "baro.stock_syncing": (
        "◆ 货单：同步中，请稍后再查",
        "◆ Inventory: syncing, please check again later",
    ),
    "baro.stock_count": (
        "◆ 货单：共 {count} 件（{counts}）",
        "◆ Inventory: {count} items ({counts})",
    ),
    "baro.color_legend": (
        "※ 金色＝杜卡德 · 青色＝现金 · 彩色标签＝商品类别",
        "※ Gold = Ducats · Cyan = Credits · Colored tag = item category",
    ),
    "baro.not_arrived": ("◆ 状态：尚未抵达", "◆ Status: Not arrived yet"),
    "baro.arrival_location": ("◆ 抵达地点：{loc}", "◆ Arrival location: {loc}"),
    "baro.arrives": ("◆ 距抵达：", "◆ Arrives: "),
    "deals.stock": ("余量{value_1}/{value_2}", "Stock {value_1}/{value_2}"),
    "deals.stock_total": ("库存{value_1}", "Total {value_1}"),
    "deals.title": ("每日特惠", "Darvo's Daily Deal"),
    "deals.empty": ("◆ 今日特惠：暂无", "◆ Today's deals: None"),
    "deals.count": ("◆ 今日特惠：{count} 件", "◆ Today's deals: {count}"),
    "deals.section": ("◆ 特惠商品", "◆ Deal Items"),
    "deals.columns": (
        "\u3000商品\u3000折后\u3000原价\u3000余量",
        "\u3000Item\u3000Sale\u3000Original\u3000Stock",
    ),
    "deals.row": (
        "· {item}\u3000{sale_price}白金\u3000原价{original_price}\u3000{value_4}\u3000",
        "· {item}\u3000{sale_price} Platinum\u3000Was {original_price}\u3000{value_4}\u3000",
    ),
    "digest.trader": ("虚空商人", "Void Trader"),
    "digest.event_deadlines": ("活动到期", "Event deadlines"),
    "digest.due_soon": ("◆ 今天到期（未来 24 小时）", "◆ Ending in the Next 24 Hours"),
    "digest.unavailable": ("※ 本次未取得：", "※ Unavailable this time: "),
    "digest.title": ("Warframe 群早报 · {day}", "Warframe Morning Digest · {day}"),
    "alerts.title": ("警报", "Alerts"),
    "alerts.empty": ("◆ 进行中：当前没有进行中的警报", "◆ Active: no alerts at the moment"),
    "alerts.count": ("{count} 条", "{count}"),
    "alerts.summary_detail": ("（{value_1}）", " ({value_1})"),
    "alerts.active": ("◆ 进行中：{summ}", "◆ Active: {summ}"),
    "alerts.next": ("◆ 最近到期：", "◆ Next to expire: "),
    "alerts.list": ("◆ 警报列表", "◆ Alert List"),
    "alerts.kind_column": ("警报", "Alert"),
    "invasions.title": ("入侵", "Invasions"),
    "invasions.empty": ("当前没有进行中的入侵", "No invasions in progress"),
    "invasions.count": ("◆ 进行中：{total} 场", "◆ Active: {total}"),
    "invasions.pagination": (
        "（第 {page}/{pages} 页，本卡 {count} 场；加 -2 / -3 翻页）",
        " (Page {page}/{pages}, {count} on this card; add -2 / -3 to turn pages)",
    ),
    "invasions.matchup": (
        "◆ {node}\u3000{at_fac}（攻） vs {vs_fac}（守）",
        "◆ {node}\u3000{at_fac} (Att) vs {vs_fac} (Def)",
    ),
    "invasions.progress": (
        "· 进度\u3000{at_fac} {at_pct}% vs {vs_pct}% {vs_fac}\u3000{lead} 领先",
        "· Progress\u3000{at_fac} {at_pct}% vs {vs_pct}% {vs_fac}\u3000{lead} leads",
    ),
    "invasions.no_rewards": (
        "· 奖励\u3000双方均无奖励物品",
        "· Rewards\u3000No reward items on either side",
    ),
    "invasions.progress_note": (
        "※ 占比为双方推进度（合计 100%），按争夺最激烈的排前面；选边前请核对两侧奖励，选错在结算前仍可更换",
        "※ Percentages are each side's progress (100% in total), the most contested first; check both sides' rewards before choosing; you can switch sides before the invasion resolves",
    ),
    "nightwave.season": ("◆ 本季：第 {season} 季", "◆ Season: {season}"),
    "nightwave.daily": ("每日", "Daily"),
    "nightwave.weekly": ("每周", "Weekly"),
    "nightwave.challenge_count": ("◆ {tag}挑战（{count} 项）", "◆ {tag} Challenges ({count})"),
    "nightwave.challenge": ("{tag}挑战", "{tag} Challenge"),
    "nightwave.standing": ("{standing} 声望", "{standing} Standing"),
    "nightwave.elite": ("[精英]", "[Elite]"),
    "nightwave.more": (
        "※ {tag}挑战另有 {value_2} 项未列出",
        "※ {value_2} more {tag} challenges not listed",
    ),
    "nightwave.empty": ("◆ 挑战：当前没有激活的挑战", "◆ Challenges: none active at the moment"),
    "incursions.title": ("钢铁之路侵袭", "Steel Path Incursions"),
    "incursions.empty": (
        "◆ 今日侵袭：暂无排期（browse.wf 排期表取不到）",
        "◆ Today's incursions: no schedule (browse.wf schedule unavailable)",
    ),
    "incursions.summary": (
        "◆ 今日侵袭：{count} 个节点｜每日重置 {remaining}",
        "◆ Today's incursions: {count} nodes ｜ Daily reset: {remaining}",
    ),
    "incursions.section": ("◆ 侵袭节点", "◆ Incursion Nodes"),
    "incursions.columns": (
        "\u3000类型\u3000派系\u3000等级\u3000地点",
        "\u3000Type\u3000Faction\u3000Level\u3000Location",
    ),
    "archimedea.unavailable": (
        "该数据源暂未开放（endpoint 未接入或返回为空）",
        "This data source is not available yet (endpoint not connected or returned empty)",
    ),
    "archimedea.week": ("◆ 本周：", "◆ This week: "),
    "archimedea.empty": ("◆ 本周任务：暂无数据", "◆ This week's missions: no data"),
    "archimedea.missions": ("◆ 本周任务", "◆ This Week's Missions"),
    "archimedea.columns": (
        "\u3000任务\u3000派系\u3000偏差\u3000风险\u3000硬化额外风险",
        "\u3000Mission\u3000Faction\u3000Deviation\u3000Risks\u3000Elite extra risks",
    ),
    "archimedea.debuffs": ("◆ 可选个人减益", "◆ Optional Personal Debuffs"),
    "archimedea.risks": ("◆ 风险说明", "◆ Risk Descriptions"),
    "archimedea.community_source": (
        "※ 任务与偏差来自社区世界状态；实际进入时以游戏内为准",
        "※ Missions and deviations come from the community world state. Verify in game when you enter",
    ),
    "archimedea.official_source": (
        "※ 任务与偏差来自 DE 官方下发；实际进入时以游戏内为准",
        "※ Missions and deviations are sent by DE; verify in game when you enter",
    ),
    "riven.auctions_title": (
        "{weapon} 紫卡拍卖（第{page}/{pages}页，共{total}条）",
        "{weapon} Riven Auctions (Page {page}/{pages}, {total} total)",
    ),
    "riven.auctions_empty": (
        "◆ 原因：没有符合条件的紫卡挂单",
        "◆ Reason: No matching riven listings",
    ),
    "riven.auctions_retry": (
        "※ ⚠ 怎么改：放宽词条 / 洗数 / 价格上限等筛选词重发；或去掉筛选只发「wr 武器名」",
        '※ ⚠ Fix: loosen the stat / reroll / price-cap filters and resend, or drop the filters and send just "wr <weapon>"',
    ),
    "riven.lowest_online": ("在线最低一口价", "Lowest online buyout"),
    "riven.lowest_offline": ("最低一口价（均离线）", "Lowest buyout (all offline)"),
    "riven.auctions_online_count": (
        "在线合计 {count} 条（共 {total} 条）",
        "{count} online ({total} total)",
    ),
    "riven.online_listings": ("在线挂单", "Online listings"),
    "common.label_separator": ("：", ": "),
    "riven.starting_bid": ("∞（起拍价 {value_1}p）", "∞ (starting {value_1}p)"),
    "market.offline": ("离线", "Offline"),
    "riven.rank_ratio": ("{rank}/{rank_max}级", "Rank {rank}/{rank_max}"),
    "market.status": ("状态", "Status"),
    "riven.rerolls": ("洗数", "Rerolls"),
    "market.rank": ("等级", "Rank"),
    "riven.buyout_column": ("\u3000一口价", "\u3000Buyout"),
    "riven.seller_columns": ("\u3000卖家\u3000信誉", "\u3000Seller\u3000Rep"),
    "riven.listed_age": ("\u3000上架{value_1}", "\u3000Listed {value_1}"),
    "riven.stats_legend": (
        "※ ▲正面词条（同色）· ▼负面词条（红色）",
        "※ ▲Positive stats (same color) · ▼Negative stats (red)",
    ),
    "events.title": ("活动", "Active Events"),
    "events.empty": ("当前没有进行中的限时活动", "No limited-time events running right now"),
    "events.count": ("◆ 进行中：{count} 项", "◆ Active: {count}"),
    "events.location": ("· 地点\u3000{value_1}", "· Location\u3000{value_1}"),
    "events.grace_period": (
        "· 时限\u3000已结束（结算宽限期）",
        "· Time Limit\u3000Ended (grace period)",
    ),
    "events.time_limit": ("· 时限\u3000", "· Time Limit\u3000"),
    "events.progress_count": (
        "· 进度\u3000{value_1}/{value_2}（{pct}%）",
        "· Progress\u3000{value_1}/{value_2} ({pct}%)",
    ),
    "events.progress": ("· 进度\u3000", "· Progress\u3000"),
    "events.info": ("· 说明\u3000", "· Info\u3000"),
    "events.rewards": ("· 奖励\u3000", "· Rewards\u3000"),
    "events.active_title": ("进行中的活动", "Active Events"),
    "resurgence.current": ("本期", "Current"),
    "resurgence.permanent": ("常驻", "Permanent"),
    "resurgence.current_count": (
        "◆ 本期可兑换：{total} 项（第 {page}/{pages} 页）",
        "◆ Current rotation: {total} items (page {page}/{pages})",
    ),
    "resurgence.table": ("◆ 兑换列表", "◆ Redemption List"),
    "resurgence.columns": ("\u3000类别\u3000名称\u3000价格", "\u3000Type\u3000Name\u3000Price"),
    "clan.empty": (
        "◆ 状态：本周暂无可用的氏族组队奖励",
        "◆ Status: No clan team rewards available this week",
    ),
    "clan.week": ("◆ {region}（第 {week} 周）", "◆ {region} (Week {week})"),
    "clan.columns": ("\u3000积分\u3000奖励", "\u3000Points\u3000Reward"),
    "clan.reward": ("· {points} 分\u3000{value_2}{cnt}", "· {points} pts\u3000{value_2}{cnt}"),
    "clan.community_source": (
        "社区源只提供本周奖励",
        "The community source only provides this week's rewards",
    ),
    "clan.weekly_title": ("每周氏族组队奖励", "Weekly Clan Rewards"),
    "flashsales.short_title": ("商城在售礼包", "Flash Sales"),
    "flashsales.empty": (
        "◆ 状态：当前没有在售的限时礼包",
        "◆ Status: No limited-time bundles on sale",
    ),
    "flashsales.count": (
        "◆ 在售礼包：共 {total} 项｜长期在售 {n_long} 项｜限时 {value_3} 项",
        "◆ On sale: {total} total｜{n_long} long-running｜{value_3} limited-time",
    ),
    "flashsales.bundles": ("◆ 礼包", "◆ Bundles"),
    "flashsales.columns": ("\u3000礼包\u3000期限", "\u3000Bundle\u3000Duration"),
    "flashsales.ongoing": ("长期在售", "Long-running"),
    "flashsales.until": ("至 {end}", "Until {end}"),
    "flashsales.pagination": (
        "※ 第{page}/{pages}页，共{total}项；加 -2 / -3 翻页",
        "※ (Page {page}/{pages}, {total} total) add -2 / -3 to flip pages",
    ),
    "flashsales.name_source": (
        "※ DE 未提供礼包中文名时显示原名",
        "※ Bundle names are shown as provided by DE",
    ),
    "flashsales.title": ("游戏内商店在售礼包", "In-Game Store Flash Sales"),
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
    "lich.online_count": (
        "在线合计 {count} 条（共 {value_2} 条）",
        "{count} online ({value_2} total)",
    ),
    "lich.lowest": ("◆ 最低价：", "◆ Lowest price: "),
    "lich.price": ("价格", "Price"),
    "lich.element": ("元素", "Element"),
    "lich.damage": ("伤害", "Damage"),
    "lich.reputation": ("信用", "Rep"),
    "lich.ephemera": ("幻纹", "Ephemera"),
    "lich.listings": (
        "◆ {state}挂单（在线优先 → 伤害降序 → 价格升序）",
        "◆ {state}Listings (online first → damage descending → price ascending)",
    ),
    "lich.legend": (
        "※ 信用 = 卖家交易信誉等级（0~5）；幻纹★ = 带幻纹；游戏在线 → 网页在线 → 离线",
        "※ Rep = seller trade reputation level (0-5); Ephemera★ = has an ephemera; In Game → Web Online → Offline",
    ),
    "relic.status": ("状态：{status}", "Status: {status}"),
    "relic.valuation_legend": (
        "※ 杜=杜卡德\u3000p=白金\u3000杜/p=每白金换到的杜卡德（越高越值）；价格来自 warframe.market 杜卡德计算器同源数据（近 1 小时）",
        "※ p = Platinum\u3000D/p = Ducats per Platinum (higher is better); prices come from the same data as the warframe.market Ducat calculator (last hour)",
    ),
    "buttons.qq_group": (
        "指令按钮填入输入框后发送；密语填入后请复制到游戏聊天。",
        "Command buttons fill the input box before sending; whispers are filled in, then copy them into the game chat.",
    ),
    "buttons.qq_direct": (
        "执行按钮直接发送；密语填入后请复制到游戏聊天。",
        "Run buttons send directly; whispers are filled in, then copy them into the game chat.",
    ),
    "buttons.unsupported": ("请手动输入指令", "Please type the command manually"),
    "buttons.copy_word": ("复制", "Copy"),
    "buttons.fill_word": ("填入", "Fill"),
    "buttons.choose": ("请选择操作：", "Choose an action:"),
    "buttons.copy_text": (
        "{label}（复制到游戏内）：\n{payload}",
        "{label} (copy into the game):\n{payload}",
    ),
    "buttons.fill_text": (
        "{label}：复制「{payload} …」补全后发送",
        '{label}: copy "{payload} ..." and complete it before sending',
    ),
    "buttons.run_text": ("{label}：发送「{payload}」", '{label}: send "{payload}"'),
    "cycles.state_missing": ("未知", "Unknown"),
    "cycles.cambion_night": ("夜晚", "Night"),
    "cycles.row": (
        "· {place}\u3000{state}\u3000{remaining}",
        "· {place}\u3000{state}\u3000{remaining}",
    ),
    "cycles.phase": ("{phase}（{state}）", "{phase} ({state})"),
    "archon.column_stage": ("阶段", "Stage"),
    "archon.column_node": ("节点", "Node"),
    "archon.column_type": ("类型", "Type"),
    "archon.column_level": ("等级", "Level"),
    "archon.color_red": ("红", "Red"),
    "archon.color_yellow": ("黄", "Yellow"),
    "archon.color_blue": ("蓝", "Blue"),
    "baro.category_weapon": ("武器", "Weapons"),
    "baro.category_mod": ("MOD", "Mods"),
    "baro.category_cosmetic": ("外观", "Cosmetics"),
    "baro.category_decoration": ("装饰", "Decor"),
    "baro.category_relic": ("遗物", "Relics"),
    "baro.category_consumable": ("消耗品", "Consumables"),
    "baro.category_bundle": ("礼包", "Bundles"),
    "baro.category_other": ("其他", "Other"),
    "currency.amount": ("{amount}{currency}", "{amount} {currency}"),
    "resurgence.rotation": ("◆ 本期剩余：{remaining}", "◆ Current rotation: {remaining}"),
    "resurgence.next": ("◆ 下一期：{name}｜{when}", "◆ Next rotation: {name}｜opens {when}"),
    "resurgence.next_unannounced": (
        "◆ 下一期：内容 DE 尚未公布｜下一轮 {when}",
        "◆ Next rotation: contents not yet announced by DE｜next round opens {when}",
    ),
    "resurgence.next_unknown": (
        "◆ 下一期：排期 DE 尚未下发（只公布到当前期）",
        "◆ Next rotation: schedule not yet released by DE (only the current rotation is published)",
    ),
    "resurgence.community_source": (
        "※ 社区源只提供本期商品，常驻货单未提供。",
        "※ The community feed only provides the current rotation; permanent stock is unavailable.",
    ),
    "resurgence.count": (
        "◆ 可兑换：本期 {current} + 常驻 {evergreen}，共 {total} 项",
        "◆ Redeemable: {current} current + {evergreen} permanent, {total} total",
    ),
    "resurgence.page_hint": (
        "（第 {page}/{pages} 页，加 -2 / -3 翻页）",
        " (Page {page}/{pages}, add -2 / -3 to flip pages)",
    ),
    "riven.roll_count": ("洗{count}次{plural}", "{count} Reroll{plural}"),
    "riven.listings": ("◆ {state}挂单{shared}", "◆ {state}Listings{shared}"),
    "riven.sort_exact": (" → 完全命中词条优先", " → exact stat matches first"),
    "riven.sort_by_price": (
        "（一口价在前{exact}，价格升序）",
        " (buyout first{exact}, price ascending)",
    ),
    "riven.sort_by_status": (
        "（一口价在前，在线优先{exact}，价格升序）",
        " (buyout first, online first{exact}, price ascending)",
    ),
    "riven.whisper_hint": (
        " · 加 -r 生成游戏内私聊密语",
        " · -r for whisper",
    ),
    "riven.rm_source": (
        "riven.market 已停服 · 来源 warframe.market 拍卖",
        "riven.market offline · Source: warframe.market auctions",
    ),
    "lich.auctions": (
        "{weapon} 玄骸拍卖（{count}条{filters}）",
        "{weapon} Lich Weapon Auctions ({count} listings{filters})",
    ),
    "lich.source": ("warframe.market 玄骸", "warframe.market Lich Weapons"),
    "lich.rep_amount": ("信用{count}", "Rep {count}"),
    "lich.ephemera_present": ("幻纹★", "Ephemera★"),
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
    "source.language.line": ("来源语言：{language}", "Source language: {language}"),
    "source.language.en": ("英文", "English"),
    "source.language.unknown": ("未提供", "Not provided"),
    "riven.market_source": ("warframe.market 紫卡", "warframe.market Rivens"),
    "push.bounty": ("⚡ 新赏金：{assignment}", "⚡ New bounty: {assignment}"),
    "push.bounties": (
        "⚡ 新赏金（{count} 条）：\n{assignments}",
        "⚡ New bounties ({count}):\n{assignments}",
    ),
    "push.fissure": (
        "⚡ 新裂隙：[{tier}] {node} · {mission}{mode} · {remaining}",
        "⚡ New Fissure: [{tier}] {node} · {mission}{mode} · {remaining}",
    ),
    "push.trader_arrived": (
        "🛒 {name} 已抵达 {place}，{remaining} 后离开",
        "🛒 {name} has arrived at {place}, leaving in {remaining}",
    ),
    "push.trader_left": ("🛒 {name} 已离开，下次再见", "🛒 {name} has left, see you next time"),
    "push.arbitration": (
        "⚖️ {name}已轮换：{mission}{rating} · 剩余 {minutes} 分钟",
        "⚖️ {name} rotated: {mission}{rating} · {minutes}m left",
    ),
    "push.arbitration_rating": (" · 评级 {rating}", " · Rating {rating}"),
    "push.arbitration_low_sample": ("（样本少）", " (low sample)"),
    "push.arbitration_note": ("\n※ 评分范围 {ranges}", "\n※ Score range {ranges}"),
    "push.alert_level": ("{lower}-{upper}级 ", "Lv {lower}-{upper} "),
    "push.alert": (
        "🔔 新警报：{name}{node} · {mission} {level}奖励：{reward}",
        "🔔 New Alert: {name}{node} · {mission} {level}Reward: {reward}",
    ),
    "push.invasion": (
        "⚔️ 新入侵：{node}（{attacker} vs {defender}）",
        "⚔️ New Invasion: {node} ({attacker} vs {defender})",
    ),
    "arbi.clock": ("{month}月{day}日 {time}", "{month} {day} {time}"),
    "arbi.filter_all": ("全部", "All"),
    "arbi.filter_efficient": ("高效", "Efficient"),
    "arbi.filter_legendary": ("传奇", "Legendary"),
    "arbi.filter_today": ("今天", "Today"),
    "arbi.filter_summary": (
        "◆ 筛选：{filter}｜共 {total} 场（{zone}）",
        "◆ Filter: {filter}｜{total} slots ({zone})",
    ),
    "arbi.schedule_heading": ("◆ 仲裁排期", "◆ Arbitration Schedule"),
    "arbi.schedule_paged": (
        "仲裁排期 · {filter}（第{page}/{pages}页，共{total}场）",
        "Arbitration Schedule · {filter} (Page {page}/{pages}, {total} total)",
    ),
    "arbi.schedule_columns": (
        "\u3000时间\u3000节点（星球）\u3000类型\u3000派系\u3000评级",
        "\u3000Time\u3000Node (Planet)\u3000Type\u3000Faction\u3000Rating",
    ),
    "arbi.table_paged": (
        "仲裁时间表（第{page}/{pages}页，共{total}条）",
        "Arbitration Timetable (Page {page}/{pages}, {total} total)",
    ),
    "arbi.table_paged_filtered": (
        "仲裁时间表 · {filter}（第{page}/{pages}页，共{total}条）",
        "Arbitration Timetable · {filter} (Page {page}/{pages}, {total} total)",
    ),
    "arbi.table_summary": (
        "◆ 范围：未来 14 天共 {total} 场（{zone}）",
        "◆ Range: {total} slots in the next 14 days ({zone})",
    ),
    "arbi.table_summary_filtered": (
        "◆ 筛选：{filter}｜未来 14 天共 {total} 场（{zone}）",
        "◆ Filter: {filter} | {total} slots in the next 14 days ({zone})",
    ),
    "arbi.table_heading": ("◆ 仲裁时间表", "◆ Arbitration Timetable"),
    "arbi.table_columns": (
        "\u3000时间\u3000节点\u3000星球\u3000类型\u3000派系\u3000评级",
        "\u3000Time\u3000Node\u3000Planet\u3000Type\u3000Faction\u3000Rating",
    ),
    "chart.high": ("最高", "High"),
    "chart.low": ("最低", "Low"),
    "chart.latest": ("最新", "Latest"),
    "archon.upgrade_note": (
        "※ {shard}有几率升级为 {upgrade}",
        "※ {shard} can be upgraded to {upgrade}",
    ),
    "incursions.note": (
        "※ 钢路节点等级 = 原节点 +100，完成任一侵袭可得{currency}",
        "※ Steel Path node level = original level +100; completing any incursion gives {currency}",
    ),
    "nightwave.standing_note": (
        "※ 完成挑战得电波声望；奖励在电波等级轨道上解锁（满级约 30 级）",
        "※ Completing challenges earns Nightwave Standing; rewards unlock along the rank track (about 30 ranks at max)",
    ),
    "alerts.columns": (
        "\u3000警报\u3000节点\u3000类型\u3000等级\u3000奖励",
        "\u3000Alert\u3000Node\u3000Type\u3000Level\u3000Reward",
    ),
    "arbi.rating_note": (
        "※ 评级：arbi.wf.wiki 官方 tierlist 优先，官方未评级的节点用「社区实测中位数」补；评分范围 S≥800 / A+≥700 / A≥600 / A-≥450 / F＜450（每小时生息）",
        "※ Rating: the official arbi.wf.wiki tierlist comes first; nodes it leaves unrated use the community measured median; score ranges S≥800 / A+≥700 / A≥600 / A-≥450 / F＜450 (per hour)",
    ),
    "arbi.median_note": (
        "※ 评级后的数字 = 社区实测每小时生息中位数（取整）",
        "※ The number after the rating = community measured median per hour (rounded)",
    ),
    "arbi.skill_note": (
        "★ 实测值（尤其「生存 / 中断」）吃队伍熟练度，普通队伍未必打得到",
        "★ Measured values (especially Survival / Disruption) depend on squad skill; an average squad may not reach them",
    ),
    "fissure.mode_count": ("{mode} {count}", "{mode} {count}"),
    "fissure.sort_note": (
        "※ 按纪元（古纪→前纪→中纪→后纪→安魂→全能）排序，同纪元内剩余时间少的在前",
        "※ Sorted by tier (Lith→Meso→Neo→Axi→Requiem→Omnia); within a tier, least time left first",
    ),
    "bounty.camp": ("小帐篷 {letter}", "Small Tent {letter}"),
    "timers.archimedea_combined": ("深层/时光科研", "Deep/Temporal Archimedea"),
    "fissure.active_count": ("{v1} 条", "{v1}"),
    "fissure.hard_count": ("钢铁 {v1}", "Steel Path {v1}"),
    "fissure.storm_count": ("九重天 {v1}", "Void Storms {v1}"),
    "fissure.limit_note": (
        "※ 共 {v1} 条，本卡只列前 {v2} 条（按上面口径排序）",
        "※ {v1} total; this card lists the first {v2} (sorted as above)",
    ),
    "fissure.hard_tag": ("钢铁", "Steel Path"),
    "fissure.storm_tag": ("九重天", "Void Storms"),
    "sortie.reward_section": (
        "◆ 完成后奖励（从下列随机 1 件）",
        "◆ Completion Reward (1 random item from the list)",
    ),
    "sortie.reward_columns": ("　奖励　稀有度　几率", "　Reward　Rarity　Chance"),
    "sortie.reward_more": (
        "※ 另有 {v1} 项未列出（其余为加成类与塑像）",
        "※ {v1} more not listed (the rest are boosters and statues)",
    ),
    "alerts.credit_reward": ("{v1}现金", "{v1} Credits"),
    "alerts.level_range": ("{v1}-{v2}级", "Lv {v1}-{v2}"),
    "bounty.heist_section": ("◆ {v1} · 抢劫", "◆ {v1} · Heists"),
    "bounty.heist_unavailable": ("　　暂无抢劫奖励池数据", "　　No heist reward pool data"),
    "bounty.unknown_region": (
        "未识别地区「{v1}」。可用关键词：地球 / 金星 / 火卫二（隔离库）/ 扎里曼 / 圣所（实验室）/ 1999 / 熔城（熔城联盟）",
        'Unrecognized region "{v1}". Available keywords: earth / venus / deimos (vault) / zariman / sanctum (lab) / 1999 / fornax',
    ),
    "bounty.region_examples": (
        "例：赏金 地球｜赏金 隔离库｜赏金 扎里曼｜赏金 圣所｜赏金 1999｜赏金 熔城",
        "e.g. bounty earth | bounty vault | bounty zariman | bounty sanctum | bounty 1999 | bounty fornax",
    ),
    "bounty.no_deep_mines": ("◆ {v1}　当前没有深矿档", "◆ {v1}　No Deep Mines tier right now"),
    "bounty.unreported_rotation": (
        "（扎里曼 / 实验室 / 1999 / 熔城赏金为轮换开放，DE 不实时下发）",
        "(Zariman / Lab / 1999 / Fornax bounties open on rotation; DE does not push them live)",
    ),
    "bounty.reward_note": (
        "※ ▣ 部件/蓝图　★ MOD　列每档全部奖励；轮次随刷新而变",
        "※ ▣ Parts/Blueprints　★ Mods　all rewards of each tier are listed; the round changes on refresh",
    ),
    "synthesis.title": ("结合仪式目标（39 种，静态库）", "Synthesis Targets (39, static)"),
    "synthesis.empty": ("结合目标表为空", "The synthesis target table is empty"),
    "synthesis.count": ("◆ 共收录：{v1} 种（静态库）", "◆ Total: {v1} (static library)"),
    "synthesis.list": ("◆ 目标一览", "◆ Target List"),
    "synthesis.columns": ("　名称　节点　类型（派系）", "　Name　Node　Type (Faction)"),
    "construction.title": ("舰队建造进度", "Fleet Construction"),
    "construction.unavailable": ("数据暂不可用", "Data unavailable"),
    "construction.active": ("◆ 袭击状态：进行中 {v1} 场", "◆ Assault status: {v1} in progress"),
    "construction.health": ("舰体完整度 {v1}%", "Hull integrity {v1}%"),
    "construction.status_unknown": (
        "◆ 袭击状态：社区源未提供详情，当前状态未知",
        "◆ Assault status: the community source gave no details; current status unknown",
    ),
    "construction.inactive": (
        "◆ 袭击状态：当前无进行中的袭击事件",
        "◆ Assault status: no assault events in progress",
    ),
    "construction.projects": ("◆ 建造项目", "◆ Construction Projects"),
    "construction.columns": (
        "　项目　阵营　进度　满 100% 后开启（3 天）",
        "　Project　Faction　Progress　Opens at 100% (3 days)",
    ),
    "construction.zero": (
        "◆ 建造进度：两个阵营均为 0（刚结束一轮事件）",
        "◆ Construction progress: both factions at 0 (a round of events just ended)",
    ),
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
    "ducats.row": ("· {v1}　{v2}　{v3}杜　{v4}p　{v5}", "· {v1}　{v2}　{v3} Ducats　{v4}p　{v5}"),
    "ducats.weighted": ("（加权 {v1}）", " (weighted {v1})"),
    "ducats.ratio_note": (
        "※ 杜/p = 每 1 白金能换到多少杜卡德，越高越值得买来换；数据源 warframe.market/tools/ducats（与官网杜卡德计算器同源）",
        "※ D/p = Ducats you get per 1 Platinum; higher means a better buy-to-convert deal. Source: warframe.market/tools/ducats (same as the official Ducat calculator)",
    ),
    "storm.title": ("九重天虚空风暴", "Void Storms"),
    "storm.empty": ("当前没有可用的虚空风暴", "No Void Storms available right now"),
    "storm.active": ("◆ 进行中：{v1} 处", "◆ Active: {v1}"),
    "storm.next": ("◆ 最近到期：", "◆ Ends soonest: "),
    "storm.list": ("◆ 风暴列表", "◆ Storm List"),
    "storm.columns": ("　纪元　节点　类型", "　Era　Node　Type"),
    "storm.note": (
        "※ 航道星舰虚空风暴裂缝，可刷对应纪元遗物",
        "※ Railjack Void Storm fissures drop relics of the matching era",
    ),
    "conclave.short_title": ("武形秘仪", "Conclave"),
    "conclave.empty": (
        "◆ 状态：当前没有可用的武形秘仪挑战",
        "◆ Status: No Conclave challenges available",
    ),
    "conclave.section": ("◆ {v1}挑战", "◆ {v1} Challenges"),
    "conclave.columns": ("　模式　挑战", "　Mode　Challenge"),
    "conclave.title": ("武形秘仪挑战（Conclave）", "Conclave Challenges"),
    "clan.empty_title": ("氏族组队奖励", "Clan Rewards"),
    "rank.warframe": ("甲价格排行", "Warframe Price Ranking"),
    "rank.weapon": ("武器价格排行", "Weapon Price Ranking"),
    "rank.mod": ("MOD卡价格排行", "MOD Price Ranking"),
    "rank.columns": (
        "　名称　当前价　最低　最高　上期中位",
        "　Name　Current　Low　High　Prev Median",
    ),
    "rank.warframes": ("甲", "Warframes"),
    "rank.weapons": ("武器", "Weapons"),
    "rank.mods": ("MOD卡", "MODs"),
    "rank.title": ("价格排行", "Price Rankings"),
    "rank.no_snapshot": (
        "暂无落盘数据，需管理员发「排行 刷新」建立全量榜单",
        'No stored data yet; an admin must send "rank refresh" to build the full rankings',
    ),
    "rank.leaders": ("◆ 各榜榜首：", "◆ Top of each list: "),
    "rank.price_note": (
        "※ 主要物品的当前成交价；当前价=48h 成交中位（真实成交·非挂单价；挂单请看「wm 物品名」）",
        '※ Current trade prices of major items; Current = 48h median of completed trades (real trades, not listing prices; see "wm <item>" for listings)',
    ),
    "rank.history_note": (
        "※ 按当前价降序；最低/最高=48h 成交区间；上期中位=前一 48 小时成交中位",
        "※ Sorted by current price, descending; Low/High = 48h trade range; Prev Median = median of the previous 48 hours",
    ),
    "rank.categories_note": (
        "※ 完整 20 名榜单：「排行 甲/武器/卡/赋能/部件/主武/副武/近战/遗物」",
        '※ Full top-20 lists: "rank warframe/weapon/mod/arcane/parts/primary/secondary/melee/relic"',
    ),
    "rank.overview_title": ("价格排行榜", "Price Rankings"),
    "rank.unknown_category": ("未知分类「{v1}」", 'Unknown category "{v1}"'),
    "rank.no_trades": (
        "该分类暂无成交数据（榜单未建立或物品无成交）",
        "No trade data for this category (rankings not built yet, or no trades)",
    ),
    "rank.leader": (
        "◆ 榜首：{v1}｜当前价 {v2}｜共 {v3} 名",
        "◆ Top: {v1}｜Current {v2}｜{v3} listed",
    ),
    "rank.current_top": (
        "◆ 前 {v1} 名 · 按当前成交中位价降序",
        "◆ Top {v1} · by current median trade price, descending",
    ),
    "rank.current_note": (
        "※ 当前价=48h 成交中位（真实成交·非挂单价）　上期中位=前一 48 小时；MOD 卡按 0 级成交计",
        "※ Current = 48h median of completed trades (real trades, not listing prices)　Prev Median = previous 48 hours; MODs counted at rank 0",
    ),
    "steel_shop.source": (
        "来源 wiki Steel Essence 页（每周轮换 8 件循环）",
        "Source: wiki Steel Essence page (weekly 8-item rotation)",
    ),
    "sliver_shop.source": (
        "来源 wiki.warframe.com/w/Riven_Sliver · 中文名取 DE 官方 language 表",
        "Source: wiki.warframe.com/w/Riven_Sliver · names from the DE official language table",
    ),
    "rotation.snapshot_unavailable": (
        "※ 元素与加成尚未取得，后台自动获取，以游戏内为准",
        "※ Elements and bonuses are not available yet; they are fetched automatically in the background, in-game values prevail",
    ),
    "rotation.snapshot_previous": (
        "（上一轮快照，数值可能已变）",
        " (previous-round snapshot, values may have changed)",
    ),
    "rotation.snapshot_current": ("（本轮快照）", " (this round's snapshot)"),
    "rotation.snapshot_stale": (
        "（数值疑似仍是上一轮：wiki 尚未完整更新，可能已变）",
        " (values look like the previous round: the wiki is not fully updated yet, they may have changed)",
    ),
    "rotation.snapshot_note": (
        "※ 元素与加成为 {v1} 快照{v2}：wiki 武器页玩家上报值（无官方 API，后台自动获取），以游戏内商店为准",
        "※ Elements and bonuses are a {v1} snapshot{v2}: player-reported values from wiki weapon pages (no official API, fetched automatically), the in-game shop prevails",
    ),
    "rank.market_source": ("warframe.market 成交", "warframe.market trades"),
    "ducats.ratio_footer": ("杜卡德/白金 越高越值得换", "Higher Ducats/Platinum is better value"),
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
    "relic_open.columns": ("　纪元　类型　节点　派系　标记", "　Era　Type　Node　Faction　Tags"),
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
        "※ 这些遗物都已入库，当前任务里刷不到；可留意阿耶（Varzia）兑换或等 DE 重新出库",
        "※ All of these relics are vaulted and cannot be farmed right now; watch for Varzia redemptions or wait for DE to unvault them",
    ),
    "parts.drops_note": (
        "※ 能掉落的是 {v1}，用「遗物 名称」可看具体出处",
        '※ Droppable: {v1}; use "relic <name>" for exact sources',
    ),
    "parts.shop_only": (
        "※ 可获取的那几把只在阿耶（Varzia）商店出售，任务里刷不到",
        "※ The obtainable ones are only sold in Varzia's shop and cannot be farmed in missions",
    ),
    "farm.title": ("刷取规划：{v1}", "Farming Plan: {v1}"),
    "farm.plan_title": ("刷取规划", "Farming Plan"),
    "farm.unconfirmed_count": ("｜待确认 {v1}", "｜Unconfirmed {v1}"),
    "farm.parts": ("◆ 部件与遗物", "◆ Parts and Relics"),
    "farm.parts_columns": ("　部件　遗物　槽位　状态", "　Part　Relic　Slot　Status"),
    "farm.more_relics": ("（另 {v1} 把）", " (+{v1} more)"),
    "farm.relic_sources": ("◆ 遗物去哪刷", "◆ Where to Farm the Relics"),
    "farm.sources_columns": ("　遗物　部件　推荐刷取点　几率", "　Relic　Part　Best Spot　Chance"),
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
        "※ 整套都已入库：留意阿耶（Varzia）轮换，或等 DE 重新出库",
        "※ The whole set is vaulted: watch Varzia's rotation or wait for DE to unvault it",
    ),
    "farm.shop_note": (
        "※ 仅阿耶兑换：遗物用阿耶精华在阿耶（Varzia）那里换，换到后同样进对应纪元的裂隙开",
        "※ Varzia only: trade Aya for the relic at Varzia, then crack it in a fissure of its era",
    ),
    "farm.sources_note": (
        "※ 刷取点按单次奖励几率排序（耐久任务的 B/C 轮按半数计）；建议遗物优先选部件在常见槽的",
        "※ Spots are ranked by per-reward chance (endless B/C rotations count half); relics with the part in a Common slot are preferred",
    ),
    "alerts.level_column": ("等级", "Level"),
    "invasions.assist": ("· 协助 {faction}　{rewards}", "· Assist {faction}　{rewards}"),
    "invasions.infestation_note": (
        "※ {faction} 入侵只能协助防御方：{faction} 从 100% 起被逐步压回 0%",
        "※ {faction} invasions can only be assisted on the defending side: {faction} start at 100% and are pushed back toward 0%",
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
    "rank.tc_category": ("{category}价格排行", "{category} Price Rankings"),
    "rank.category_warframe": ("甲", "Warframe"),
    "rank.category_weapon": ("武器", "Weapon"),
    "rank.category_mod": ("卡", "Mod"),
    "rank.category_parts": ("部件", "Parts"),
    "rank.category_arcane": ("赋能", "Arcane"),
    "rank.category_primary": ("主武", "Primary"),
    "rank.category_secondary": ("副武", "Secondary"),
    "rank.category_melee": ("近战", "Melee"),
    "rank.category_relic": ("遗物", "Relic"),
    "rank.minimum_trades": (
        "※ 48 小时成交不足 {count} 笔的物品不进榜（防冷门物品的刷单 / RMT 过账价把榜单带偏）",
        "※ Items with fewer than {count} trades in 48h are left out (keeps wash trades / RMT prices on obscure items from skewing the rankings)",
    ),
    "bounty.radiant_relic": ("{relic}（光辉）", "{relic} (Radiant)"),
    "bounty.location": ("{location}（{region}）", "{location} ({region})"),
    "market.single_part": (
        "※ 单查某个部件：wm 部件名（如 wm 席瓦蓝图）",
        "※ Single part: wm <part name> (e.g. wm Ash Prime Chassis Blueprint)",
    ),
    "ducats.tier_gold": ("金垃圾（稀有部件 100 杜卡德）", "Gold Parts (Rare parts, 100 Ducats)"),
    "ducats.tier_silver": (
        "银垃圾（非稀有部件 45-65 杜卡德）",
        "Silver Parts (non-Rare parts, 45-65 Ducats)",
    ),
    "ducats.tier_bronze": (
        "铜垃圾（常见部件 15-25 杜卡德）",
        "Bronze Parts (Common parts, 15-25 Ducats)",
    ),
    "valence.element_help": (
        "元素写成：电 / 火 / 冰 / 毒 / 冲击 / 磁力 / 辐射，例如「武器融合 电60 火58」",
        'Write elements as electricity / heat / cold / toxin / impact / magnetic / radiation, e.g. "valence electricity60 heat58"',
    ),
    "valence.title": ("效价融合", "Valence Fusion"),
    "valence.bonus": ("加成 {v1}%", "Bonus {v1}%"),
    "valence.steps": (
        "｜到满值还需 {v1} 次融合（用同数值材料）",
        "｜{v1} more fusions to the cap (using materials of equal value)",
    ),
    "valence.result": ("◆ 融合结果：{v1}", "◆ Fusion result: {v1}"),
    "valence.item_note": (
        "※ 必须是同款武器（同一把 Kuva/Tenet/Coda，同系列不同名不行）",
        "※ Both must be the same weapon (the same Kuva/Tenet/Coda weapon; different weapons of one series do not work)",
    ),
    "valence.receiver_note": (
        "※ 只有受体会被保留：材料的催化剂 / Forma / 架式 Forma / 透镜都不转移，务必用投资多的那把当受体",
        "※ Only the receiver is kept: the material's Orokin Catalyst / Forma / Stance Forma / Lens do not transfer, so always use the more invested weapon as the receiver",
    ),
    "valence.cap_note": (
        "※ 满值判定：≥58% 即进位到 60%，所以材料 ≥52.8% 可一步满值",
        "※ Cap rule: ≥58% rounds up to 60%, so a material ≥52.8% reaches the cap in one step",
    ),
    "valence.total_steps": (
        "◆ 共需：{v1} 次融合（用同数值材料；材料数值越高可少几次）",
        "◆ Total needed: {v1} fusions (using materials of equal value; a higher material needs fewer)",
    ),
    "valence.path": ("◆ 融合轨迹（从 {v1}% 到 60%）", "◆ Fusion path (from {v1}% to 60%)"),
    "valence.capped": ("已是满值", "Already at the cap"),
    "valence.instant_cap": (
        "※ 材料 ≥58% 时受体无需再看自身数值，融合后直接 60%",
        "※ With a material ≥58% the receiver's own value no longer matters; the result is 60%",
    ),
    "valence.plan_title": ("效价融合规划", "Valence Fusion Plan"),
    "valence.no_values": ("没有给出可计算的数值", "No values to calculate"),
    "valence.resend": ("按上面的示例重发", "Resend following the examples above"),
    "valence.example_pair": (
        "· 武器融合 电60 火58　两把融合的结果与可选元素",
        "· valence electricity60 heat58　result and element choice for two weapons",
    ),
    "valence.example_steps": (
        "· 武器融合 44　　　　　从 44% 到 60% 需要融合几次",
        "· valence 44　　　　　fusions needed from 44% to 60%",
    ),
    "valence.elements": ("支持元素", "Supported elements"),
    "valence.element_list": (
        "电 / 火 / 冰 / 毒 / 冲击 / 磁力 / 辐射",
        "electricity / heat / cold / toxin / impact / magnetic / radiation",
    ),
    "valence.materials": ("◆ 融合材料：{labels}", "◆ Materials: {labels}"),
    "valence.material_separator": (" + ", " + "),
    "valence.elements_same": (
        "◆ 元素：{elements}（同元素，无需选择）",
        "◆ Element: {elements} (same element, no choice needed)",
    ),
    "valence.elements_choose": (
        "◆ 元素：{elements}（任选其一，不会合成复合元素）",
        "◆ Element: {elements} (pick either; elements never combine into composites)",
    ),
    "valence.element_separator": (" 或 ", " or "),
    "valence.formula": (
        "◆ 公式：结果 = 较高值 {percent}% × 1.1{rounding}",
        "◆ Formula: result = higher value {percent}% × 1.1{rounding}",
    ),
    "valence.rounding": (" → ≥58% 直接进位 60%", " → ≥58% rounds up to 60%"),
    "calendar.title": ("1999 日历", "1999 Calendar"),
    "descendia.floor_count": ("◆ 本周 {v1} 层", "◆ Floors: {v1}"),
    "descendia.rotation_note": (
        "※ 每周轮换 21 层（7/14/21 层为检查点）；中文名取自游戏内官方文案，进本前以实机为准",
        "※ 21 floors rotate weekly (floors 7/14/21 are checkpoints); names come from the in-game official text, verify in game before entering",
    ),
    "descendia.this_week": ("◆ 本周：", "◆ This week: "),
    "calendar.season": ("◆ 本季：第 {v1} 年 · {v2}季", "◆ Season: Year {v1} · {v2}"),
    "calendar.schedule": (
        "◆ 排期：共 {v1} 天有事件（{v2}）",
        "◆ Schedule: {v1} days with events ({v2})",
    ),
    "calendar.no_events": ("本季暂无排定事件", "No events scheduled this season"),
    "descendia.unavailable": (
        "暂无数据（DE Descents 取不到）",
        "No data (DE Descents unavailable)",
    ),
    "descendia.floor_goal": ("第 {v1} 层：{v2}", "Floor {v1}: {v2}"),
    "calendar.unavailable": ("日历数据暂不可用", "Calendar data unavailable"),
    "descendia.floor": ("· 炼狱", "· Floor"),
    "descendia.checkpoint_wisp": ("祝福二选一", "Blessing: pick 1 of 2"),
    "descendia.checkpoint_harrow": ("祝福二选一·附代价", "Blessing: pick 1 of 2 · with a cost"),
    "descendia.checkpoint_devil": ("击败罗瑟", "Defeat the final boss"),
    "descendia.caveat": (
        "※ 以下目标采用科研风险的官方名称，仍需在游戏内确认：{names}",
        "※ These names use official Archimedea risk text and need in-game confirmation: {names}",
    ),
    "calendar.section_challenge": ("待办清单", "To-Do List"),
    "calendar.section_reward": ("选择奖励", "Reward Choice"),
    "calendar.section_upgrade": ("增益覆写", "Buff Override"),
    "calendar.ends": ("｜季末重置 {remaining}", " ｜ Season ends: {remaining}"),
    "bounty.community_observed": ("社区观测", "Community-observed"),
    "steel_shop.stock": (
        "◆ 常驻商品：共 {v1} 件，可随时购买",
        "◆ Permanent stock: {v1} items, always available",
    ),
    "steel_shop.items": ("◆ 商品", "◆ Items"),
    "steel_shop.source_note": (
        "※ 精华获取：钢铁之路侵袭 5/个 · Acolyte 2/个 · 夜灵 1/个 · 钢铁裂隙开核桃 1/个 · 清完星球 25",
        "※ Essence sources: Steel Path Incursions 5 each · Acolyte 2 each · Eidolon 1 each · Steel Path fissure Crack Relics 1 each · clearing a planet 25",
    ),
    "steel_shop.total": (
        "※ 轮换按官方锚点推算；各商品精华总价 {v1}（常驻全买 + 轮换各一次）",
        "※ Rotation is estimated from the official anchor; total Essence cost {v1} (all permanent items + each rotation item once)",
    ),
    "steel_shop.title": ("钢铁精华兑换（Teshin 荣誉商店）", "Steel Essence Shop (Teshin's Honors)"),
    "sliver_shop.stock": (
        "◆ 常驻商品：共 {v1} 件（限购 = 每周可购次数）",
        "◆ Permanent stock: {v1} items (limit = purchases per week)",
    ),
    "sliver_shop.list": ("◆ 兑换列表", "◆ Exchange List"),
    "sliver_shop.columns": ("　商品　价格　每周限购", "　Item　Price　Weekly limit"),
    "sliver_shop.source_note": (
        "※ 碎块获取：开安魂遗物、航道星舰任务、钢铁之路卓越者；每周限购按 wiki 原文（未明示者按一次性解锁）",
        "※ Slivers come from cracking Requiem relics, Railjack missions and Steel Path Eximus; weekly limits follow the wiki (items without a stated limit count as one-time unlocks)",
    ),
    "sliver_shop.title": (
        "裂罅碎块兑换（Palladino · 钢铁守望）",
        "Riven Sliver Shop (Palladino · Iron Wake)",
    ),
    "acrichis.count": ("◆ 本周货单：{v1} 件", "◆ This week's inventory: {v1} items"),
    "acrichis.inventory": ("◆ 货单", "◆ Inventory"),
    "acrichis.snapshot_note": (
        "※ 每周一 00:00 UTC 轮换（与其它周常同点）；本周货单为社区维护快照，DE 不下发",
        "※ Rotates every Monday 00:00 UTC (same as other weekly resets); this week's inventory is a community-maintained snapshot, not sent by DE",
    ),
    "acrichis.week_title": ("{vendor}本周货单", "{vendor} Weekly Inventory"),
    "steel_shop.item_limit": ("（每周限 {count} 件）", " ({count} per week)"),
    "steel_shop.current": (
        "◆ 本周轮换：{name}（{cost} 精华）｜第 {week}/{weeks} 周 · 每周限购 1 次",
        "◆ This week: {name} ({cost} Essence)｜Week {week}/{weeks} · limit 1 per week",
    ),
    "steel_shop.next": (
        "◆ 下周轮换：{name}（{cost} 精华）",
        "◆ Next week: {name} ({cost} Essence)",
    ),
    "steel_shop.rotation": ("｜距轮换 {remaining}", " ｜ Rotation {remaining}"),
    "steel_shop.group_upgrades": ("Upgrades & Resources", "Upgrades & Resources"),
    "steel_shop.group_armor": ("Armor & Ephemera", "Armor & Ephemera"),
    "steel_shop.group_decor": ("Mods & Decor", "Mods & Decor"),
    "steel_shop.group_glyphs": ("Warframe Action Glyphs", "Warframe Action Glyphs"),
    "steel_shop.group_capture": ("The Teacher Photobooth Series", "The Teacher Photobooth Series"),
    "steel_shop.item": ("· {name}　{cost} 精华", "· {name}　{cost} Essence"),
    "sliver_shop.reset": (
        "◆ 限购重置：周一 00:00 UTC｜{remaining}",
        "◆ Limits reset: Mon 00:00 UTC ｜ Reset {remaining}",
    ),
    "sliver_shop.item": ("· {name}　{cost} 碎块　{limit}", "· {name}　{cost} Slivers　{limit}"),
    "acrichis.item": ("· {name}　{price} {currency}", "· {name}　{price} {currency}"),
    "acrichis.refresh": ("｜距下次刷新 {remaining}", " ｜ Refresh: {remaining}"),
    "acrichis.columns": ("　商品　价格", "　Item　Price"),
    "rotation.pending": ("待获取", "Pending"),
    "incarnon.stock": ("◆ 本周灵化武器（{v1} 件）", "◆ This week's Incarnon weapons ({v1})"),
    "incarnon.variants": ("（{v1}）", " ({v1})"),
    "incarnon.cadence": (
        "※ 周一 00:00 UTC 换轮（本周期共 {v1} 周，循环往复）；每周可在钢铁回廊 Tier 5 / Tier 10 各选 1 个灵化适配器",
        "※ Rotates Monday 00:00 UTC ({v1}-week cycle, repeating); each week you can pick 1 Incarnon Adapter at Steel Path Circuit Tier 5 / Tier 10",
    ),
    "incarnon.anchor": (
        "来源 Update 43 官方轮换表 · 锚点 Week {v1} 起于 {v2}（周一 UTC）",
        "Source: Update 43 official rotation table · anchor Week {v1} starting {v2} (Monday UTC)",
    ),
    "coda.batch": (
        "◆ 当前批次：⟦q⟧{v1} 批⟦/q⟧｜共 {v2} 批轮换，每 {v3} 天换一次",
        "◆ Current batch: ⟦q⟧{v1}⟦/q⟧｜{v2} batches rotate, every {v3} days",
    ),
    "coda.next_items": ("◆ 下一批 {v1}：", "◆ Next batch {v1}: "),
    "coda.stock": ("◆ 本批武器（{v1} 把）", "◆ This batch's weapons ({v1})"),
    "tenet.stock": (
        "◆ 常驻武器（{v1} 把，随到随买，各 40 个堕落全息密钥）",
        "◆ Permanent weapons ({v1}, buy any time, 40 Corrupted Holokeys each)",
    ),
    "incarnon.title": ("本周钢铁回廊灵化", "Weekly Incarnon Rotation"),
    "tenet.title": ("Ergo 信条武器轮换", "Ergo Tenet Weapon Rotation"),
    "coda.title": ("Coda 终幕武器轮换", "Coda Weapon Rotation"),
    "incarnon.week": (
        "◆ 本周：第 {week}/{weeks} 周｜距换轮 {remaining}",
        "◆ This week: week {week}/{weeks}｜rotation ends: {remaining}",
    ),
    "incarnon.next": ("◆ 下周：", "◆ Next week: "),
    "coda.next_batch": ("◆ 距换批：{remaining}（{when}）", "◆ Next batch: {remaining} ({when})"),
    "coda.vendor_note": (
        "{vendor} 交替出售两批武器，比 {glast} 的元素加成刷新晚 24 小时。",
        "{vendor} alternates two batches, 24 hours after {glast}'s bonus refresh.",
    ),
    "tenet.refresh": (
        "◆ 距元素加成重生成：{remaining}（{when}，每 {days} 天一次）",
        "◆ Element bonuses regenerate: {remaining} ({when}, every {days} days)",
    ),
    "tenet.vendor_note": ("中继站可用 {currency} 兑换。", "Exchange {currency} at a relay."),
    "construction.source": (
        "数据源：DE worldState（ProjectPct / Goals）",
        "Source: DE worldState (ProjectPct / Goals)",
    ),
    "synthesis.research": ("（研究版）", " [Research]"),
    "synthesis.mission_faction": ("{mission}（{faction}）", "{mission} ({faction})"),
    "construction.project": (
        "· {name}　{faction}　{progress}%　「{event}」战术警报",
        '· {name}　{faction}　{progress}%　"{event}" Tactical Alert',
    ),
    "construction.progress_note": (
        "※ 建造进度全服累计。",
        "※ Construction progress is server-wide.",
    ),
    "timers.section_open_world": ("◆ 开放世界", "◆ Open World"),
    "timers.section_daily": ("◆ 每日", "◆ Daily"),
    "timers.section_weekly": (
        "◆ 每周（周一 00:00 UTC 统一重置）",
        "◆ Weekly (all reset Mon 00:00 UTC)",
    ),
    "timers.section_other": ("◆ 其它周期", "◆ Other Cycles"),
    "timers.rotation_plains": ("昼夜交替", "Day / Night"),
    "timers.rotation_vallis": ("温度周期", "Warm / Cold"),
    "timers.rotation_cambion": ("Fass / Vome", "Fass / Vome"),
    "timers.rotation_duviri": ("情绪轮换", "Mood rotation"),
    "timers.rotation_zariman": ("Corpus / Grineer", "Corpus / Grineer"),
    "timers.rotation_sortie": ("重置", "Reset"),
    "timers.rotation_steel": ("侵袭 · 每日重置", "Incursions · daily reset"),
    "timers.rotation_arbitration": ("每小时轮换", "Hourly rotation"),
    "timers.rotation_archon": ("周常重置", "Weekly reset"),
    "timers.rotation_deep": ("周常重置", "Weekly reset"),
    "timers.rotation_temporal": ("周常重置", "Weekly reset"),
    "timers.rotation_descendia": ("周常 21 层", "21 floors weekly"),
    "timers.rotation_incarnon": ("周常轮换", "Weekly rotation"),
    "timers.rotation_calendar": ("季末重置", "Season-end reset"),
    "timers.rotation_weekly": ("周一 00:00 UTC", "Mon 00:00 UTC"),
    "timers.name_weekly": ("本周重置", "Weekly Reset"),
    "timers.rotation_tenet": ("每 4 天", "Every 4 days"),
    "timers.name_tenet": ("信条武器", "Tenet Weapons"),
    "timers.rotation_coda": ("每 4 天", "Every 4 days"),
    "timers.rotation_baro": ("抵达", "Arrival"),
    "timers.rotation_nightwave": ("赛季结束", "Season ends"),
    "bounty.tents_ostrons": (
        "※ 小帐篷 = 平野三处营地的当前赏金（按 DE 世界种子推算，与游戏内一致）；蓝字 = 快速任务",
        "※ Small tents = the current bounties at the three Plains camps (derived from the DE world seed, matches the game); blue text = fast tasks",
    ),
    "bounty.tents_solaris_united": (
        "※ 以上为金星七处赏金点位的当前赏金（按 DE 世界种子推算，与游戏内一致）；「未定名」= 官方简中尚未翻译该点位",
        "※ Current bounties at the seven Orb Vallis locations (derived from the DE world seed, matches the game)",
    ),
    "conclave.mode_all": ("全部模式", "All Modes"),
    "conclave.mode_any": ("不限", "Any Mode"),
    "conclave.challenge_goals": ("进球", "Score goals"),
    "conclave.challenge_weekly": ("完成标准周常挑战", "the standard set of weekly challenges"),
    "conclave.category_daily": ("每日", "Daily"),
    "conclave.category_weekly": ("每周", "Weekly"),
    "conclave.standing_note": (
        "※ 声望：每周三项全完成得 50,000（另附站内信奖励）；每日挑战 500/1,500/3,000 声望，高级(Focused) 6,000",
        "※ Standing: completing all three weekly challenges gives 50,000 (plus inbox rewards); daily challenges give 500/1,500/3,000, Focused challenges 6,000",
    ),
    "queue.closing": ("队列正在关闭，请稍后再试", "Queue is shutting down. Try again shortly."),
    "queue.timeout": ("排队超时，请稍后重试", "Queue wait timed out. Try again shortly."),
    "queue.full": ("排队已满，请稍后再试", "Queue is full. Try again shortly."),
    "queue.position": (
        "⏳ {label}已排队，入队时第 {position} 位，轮到后自动处理",
        "⏳ {label} queued at position {position}. It will start automatically.",
    ),
    "buttons.unknown_chat": ("这条按钮没有可识别的会话。", "This button has no recognizable chat."),
    "buttons.invalid_or_expired": (
        "按钮已过期、重复提交或不属于当前会话/用户。",
        "This button has expired, was already used, or does not belong to this chat/user.",
    ),
    "card.text_title": ("【{title}】", "[{title}]"),
    "arbi.invalid_data": (
        "仲裁排期数据源格式异常（{field}）",
        "Invalid arbitration schedule data ({field})",
    ),
    "arbi.schedule_expired": (
        "仲裁排期表已于 {end} 到期，数据源 arbi.wf.wiki 尚未更新；为避免显示错误场次，暂停推算",
        "The arbitration schedule expired on {end} and arbi.wf.wiki has not updated yet; projection is paused to avoid showing wrong slots",
    ),
    "source.community_default": ("社区 warframestat", "warframestat community world state"),
    "source.community_custom": ("自定义社区世界状态", "custom community world state"),
    "source.de_fallback": ("（DE 后备）", " (DE fallback)"),
    "source.snapshot": (
        "数据源：{label}｜快照 {timestamp}",
        "Source: {label}｜Snapshot {timestamp}",
    ),
    "item.blueprint_suffix": ("蓝图", " Blueprint"),
    "common.level": ("{level}级", "Lv {level}"),
    "resurgence.unlisted": ("{name}（未收录）", "{name} (unlisted)"),
    "archimedea.difficulty_hard": ("硬化", "Elite"),
    "archimedea.difficulty_normal": ("普通", "Normal"),
    "construction.assault_line": (
        "※ ⚠ 袭击进行中：{name} → {victim}",
        "※ ⚠ Assault in progress: {name} → {victim}",
    ),
    "construction.relay_fallback": ("一座中继站", "a relay"),
    "fissure.tier_range_hint": (
        "※ 裂隙档位只支持 T1–T6（T1古纪 / T2前纪 / T3中纪 / T4后纪 / T5安魂 / T6全能）",
        "※ Fissure tiers only support T1-T6 (T1=Lith, T2=Meso, T3=Neo, T4=Axi, T5=Requiem, T6=Omnia)",
    ),
    "fissure.filter_help": (
        "※ 可用筛选词：钢铁 / 九重天 / 普通 / 虚空 ｜ 纪元 古纪…全能（T1–T6）｜ 任务类型（生存 / 防御 / 中断…）｜ 节点或星球名；空格分开 = 同时满足，逗号分开 = 任一满足",
        "※ Available filter words: steel / storm / normal / void ｜ tier lith...omnia (T1-T6) ｜ mission type (survival / defense / disruption ...) ｜ node or planet name; space = AND, comma = OR",
    ),
    "fissure.single_card_note": (
        "※ 裂隙使用单卡展示，无需翻页",
        "※ Fissures use a single card; no paging needed",
    ),
    "fissure.filter_footer": ("筛选：{filter}", "Filter: {filter}"),
    "rotation.pull_fresh": ("本地已是最新", "Local data is already up to date"),
    "rotation.pull_via_community": (
        "（wiki 抓不到，用的社区快照）",
        " (wiki unreachable, used the community snapshot)",
    ),
    "rotation.pull_via_wfhelper": (
        "（wiki 抓不到，用的 WFHelper）",
        " (wiki unreachable, used WFHelper)",
    ),
    "rotation.pull_updated": (
        "已更新为 wiki 最新数据{via}",
        "Updated to the latest wiki data{via}",
    ),
    "rotation.pull_not_updated": (
        "wiki 还没人更新本轮数据，未覆盖（后台会继续重抓）",
        "The wiki has not been updated for this round yet, nothing overwritten (the background keeps retrying)",
    ),
    "rotation.pull_no_community": (
        "wiki 与社区快照都取不到",
        "Neither the wiki nor the community snapshot is reachable",
    ),
    "rotation.pull_failed": ("重抓失败（详见日志）", "Re-fetch failed (see the log)"),
    "bounty.no_paging": (
        "※ 赏金不分页：一览已列全部地区，发「赏金 <地区>」看该地区详情",
        '※ Bounties are not paged: the overview lists every region; send "bounty <region>" for one region',
    ),
    "rotation.table_unwired": (
        "该轮换的数据表（core/data/rotations.json -> {key}）尚未接线，请按当前版本校准后填入",
        "The data table for this rotation (core/data/rotations.json -> {key}) is not wired up yet; calibrate it for the current version and fill it in",
    ),
    "rotation.current": ("当前：{items}", "Current: {items}"),
    "rotation.next": ("下一轮：{items}", "Next: {items}"),
    "rotation.pull_rate_limit": (
        "※ 这一小时已重抓 {count} 次（上限 {limit} 次），{minutes} 分钟后可再试；下面是当前数据",
        "※ Already re-fetched {count} times this hour (limit {limit}); try again in {minutes}m. Current data below",
    ),
    "rotation.pull_cooldown": (
        "※ 刚重抓过，{minutes} 分钟后可再试（群管理不受限）；下面是当前数据",
        "※ Just re-fetched; try again in {minutes}m (group admins are exempt). Current data below",
    ),
    "rotation.pull_in_progress": (
        "※ 正在重抓中，请稍后再查；下面是当前数据",
        "※ A re-fetch is in progress, check again shortly. Current data below",
    ),
    "rotation.pull_error": (
        "※ 重抓失败：{error}；下面是当前数据",
        "※ Re-fetch failed: {error}. Current data below",
    ),
    "rotation.pull_done": ("※ 已从源头重抓：{status}", "※ Re-fetched from the source: {status}"),
    "error.internal": (
        "⚠️ 内部错误，请稍后重试或联系管理员查看日志",
        "⚠️ Internal error. Please try again later or ask an admin to check the logs",
    ),
    "qq.page_limit": (
        "本次结果超过 QQ 回复页数额度，请在原指令后加 -w 查看完整文字。",
        "This result exceeds the QQ reply page limit. Add -w to the command to see the full text.",
    ),
    "menu.qq_title": (
        "📋 QQ 官方「指令面板」录入清单（开放平台管理端 → 高级设置，指令类型选「指令」）",
        "📋 QQ official bot command panel (open platform console → Advanced settings, type: command)",
    ),
    "menu.qq_hint": (
        "点选后指令会填进输入框，带参数的补上名称再发送；群聊需要 @机器人。",
        "Tapping an entry fills it into the input box; add the name where needed, then send. In groups, mention the bot.",
    ),
    "menu.registered": (
        "Telegram / Discord：已注册以下指令，AstrBot 会自动同步到平台菜单：",
        "Telegram / Discord: these commands are registered and AstrBot syncs them to the platform menu:",
    ),
    "menu.not_supported": (
        "Telegram / Discord：当前 AstrBot 不支持指令注册，平台菜单不会同步。",
        "Telegram / Discord: this AstrBot version cannot register commands, so no menu is synced.",
    ),
    "digest.off": (
        "本群早报未开启。用 .早报 开启 [08:00]",
        "Digest is off. Use .digest on [08:00]",
    ),
    "digest.schedule": ("本群早报每天 {clock}（{zone}）", "Daily digest at {clock} ({zone})"),
    "digest.push_paused": ("，推送暂停", "; push is paused"),
    "digest.bad_time": ("时间请用 24 小时制 HH:MM", "Use a 24-hour time in HH:MM"),
    "digest.enable_push_first": ("请先发 .开启 推送", "Enable group push with .enable push first"),
    "digest.usage": (
        "用法：.早报 开启 [08:00] / .早报 关闭 / .早报",
        "Usage: .digest on [08:00] / .digest off / .digest",
    ),
    "digest.enabled": ("早报已开启，每天 {clock}（{zone}）", "Digest enabled at {clock} ({zone})"),
    "digest.disabled": ("早报已关闭", "Digest disabled"),
    "admin.group_only": ("请在群聊内管理这些设置", "Manage these settings in a group chat"),
    "admin.permission_required": (
        "⛔ 该指令需要群管理员权限",
        "⛔ Group admin permission required",
    ),
    "admin.save_failed": (
        "群设置保存失败，请稍后再试",
        "Group settings could not be saved; try again later",
    ),
    "admin.disabled_list": ("本群已禁用：{commands}", "Disabled in this group: {commands}"),
    "admin.cmd_usage": (
        "用法：.禁用 指令 [指令…] / .启用 指令；帮助和状态始终可用",
        "Usage: .disablecmd <command...> / .enablecmd <command>; help and status stay available",
    ),
    "admin.cmd_disabled": ("已禁用：{commands}", "Disabled: {commands}"),
    "admin.cmd_enabled": ("已启用：{commands}", "Enabled: {commands}"),
    "admin.alias_empty": ("本群没有自定义别名", "No aliases in this group"),
    "admin.alias_removed": ("已移除别名：{word}", "Alias removed: {word}"),
    "admin.alias_invalid": (
        "别名无效或与已有指令冲突",
        "Invalid alias or conflicting command name",
    ),
    "admin.alias_limit": ("每群最多 20 个别名", "Up to 20 aliases per group"),
    "admin.alias_added": ("已添加别名：{word} → {target}", "Alias added: {word} → {target}"),
    "admin.alias_usage": (
        "用法：.别名 添加 <新词> <现有指令> / .别名 删除 <新词> / .别名 列表",
        "Usage: .alias add <alias> <command> / .alias remove <alias> / .alias list",
    ),
    "admin.platform_usage": ("用法：.默认平台 pc/ps/xb/sw", "Usage: .platform pc/ps/xb/sw"),
    "admin.platform_set": (
        "✅ 本群默认平台已设为 {display}（{plat}），可用 -pc/-ps 等临时覆盖",
        "✅ Default platform for this chat set to {display} ({plat}). Use -pc/-ps etc. for a one-off override",
    ),
    "admin.platform_current": ("当前默认平台：{display}", "Current default platform: {display}"),
    "admin.switch_usage": ("用法：.开启 推送 / .关闭 推送", "Usage: .enable push / .disable push"),
    "admin.push_resumed": ("，已有 {count} 条订阅恢复推送", "; {count} subscription(s) resumed"),
    "admin.push_ready": (
        "，可以用「蹲 类型」订阅推送了",
        '; you can now subscribe with "subscribe <type>"',
    ),
    "admin.push_paused": (
        "，已有 {count} 条订阅暂停（订阅保留，重新 .开启 推送 后恢复）",
        "; {count} subscription(s) paused (kept; they resume after .enable push)",
    ),
    "admin.switch_push_on": ("✅ 推送功能已开启{tail}", "✅ Push enabled{tail}"),
    "admin.switch_push_off": ("✅ 推送功能已关闭{tail}", "✅ Push disabled{tail}"),
    "admin.switch_chat_on": ("✅ 聊天功能已开启{tail}", "✅ Chat enabled{tail}"),
    "admin.switch_chat_off": ("✅ 聊天功能已关闭{tail}", "✅ Chat disabled{tail}"),
    "admin.anchor_deprecated": (
        "「.锚点」已废弃：仲裁表现在按 arbi.wf.wiki 的确定性排期自动推算，不需要手动校准。\n· 看当前与下一小时场次：发「仲裁」\n· 看未来 14 天排期：发「仲裁表」（可筛类型，如「仲裁表 生存」）",
        '".锚点" is deprecated: the Arbitration table is now computed from the arbi.wf.wiki fixed schedule and needs no manual calibration.\n- Current and next-hour missions: send "arbitration"\n- The next 14 days: send "arbtable" (filter by type, e.g. "arbtable survival")',
    ),
    "arbi.wait_fix": (
        "稍后再查，等数据源更新排期表后恢复",
        "Check again later, once the data source updates the schedule",
    ),
    "arbi.schedule_title": ("仲裁排期", "Arbitration Schedule"),
    "arbi.title": ("仲裁", "Arbitration"),
    "arbi.now_title": ("当前仲裁", "Current Arbitration"),
    "arbi.table_title": ("仲裁时间表", "Arbitration Timetable"),
    "arbi.no_slots_14d": (
        "该筛选条件下未来 14 天内没有仲裁场次",
        "No arbitration slots match this filter in the next 14 days",
    ),
    "arbi.loosen_filter": ("放宽或更换筛选词重发", "Loosen or change the filter and resend"),
    "arbi.filterable_types": ("可筛选类型", "Filterable types"),
    "arbi.rating_filter_label": ("评级筛选", "Rating filter"),
    "arbi.rating_filter_values": (
        "高效（S/A+/A） / 传奇（S）",
        "efficient (S/A+/A) / legendary (S)",
    ),
    "arbi.low_sample_note": (
        "※ 评级带「{mark}」= 样本少：该节点社区实测不足 {limit} 条记录，档位仅供参考",
        '※ A rating marked "{mark}" = small sample: fewer than {limit} community records for this node, tier for reference only',
    ),
    "arbi.rate_unrated": ("评级：未评级", "Rating: Unrated"),
    "arbi.rate_arbi": ("评级：{tier}（arbi 社区评级）", "Rating: {tier} (arbi community rating)"),
    "arbi.rate_measured_low": (
        "评级：{tier}（社区实测中位 · 样本少）",
        "Rating: {tier} (community measured median · small sample)",
    ),
    "arbi.rate_measured": (
        "评级：{tier}（社区实测中位）",
        "Rating: {tier} (community measured median)",
    ),
    "arbi.vitus_rate": (
        "\u3000生息效率 {median}/小时（n={count}，社区实测中位数）",
        "\u3000Vitus Essence rate {median}/h (n={count}, community measured median)",
    ),
    "arbi.next_efficient_none": (
        "◆ 下次高效：排期内暂无（未来排期里没有 S / A+ / A 的场次）",
        "◆ Next Efficient: none in the schedule (no S / A+ / A slots ahead)",
    ),
    "arbi.next_efficient_prefix": ("◆ 下次高效：{clock}", "◆ Next Efficient: {clock}"),
    "arbi.next_efficient_in": ("｜还有 {left}", "｜{left}"),
    "arbi.now_node_system": ("{name}（{system}）", "{name} ({system})"),
    "arbi.now_mission": (
        "◆ 当前仲裁：{node}\u3000{mission}\u3000{faction}",
        "◆ Current Arbitration: {node}\u3000{mission}\u3000{faction}",
    ),
    "arbi.now_slot": ("◆ 本场时段：{slot}｜{remaining}", "◆ This Slot: {slot}｜{remaining}"),
    "arbi.next_hour": ("◆ 下一小时：{content}", "◆ Next Hour: {content}"),
    "arbi.schedule_end": ("（排期表已到末尾）", "(end of schedule)"),
    "arbi.now_filter_hint": (
        "※ 筛选：发「仲裁 类型 / 高效 / 传奇 / 今天」，类型 {types}",
        '※ Filter: send "arbitration <type> / efficient / legendary / today"; types: {types}',
    ),
    "arbi.tier_note_unofficial": (
        "{note}（实测非官方，仅供参考）",
        "{note} (measured, unofficial; for reference only)",
    ),
    "arbi.now_skill_note": (
        "★ 实测值（尤其「生存 / 中断」）来自上传记录的高水平队伍，普通队伍未必打得到",
        "★ Measured values (especially Survival / Disruption) come from high-level squads' uploaded runs; an average squad may not reach them",
    ),
    "arbi.now_footer": ("排期·节点·等级 arbi.wf.wiki", "Schedule · Nodes · Tiers arbi.wf.wiki"),
    "arbi.table_unknown_filter": (
        "仲裁表：不认识的筛选词「{words}」",
        'Arbitration table: unknown filter "{words}"',
    ),
    "arbi.table_pick_type": (
        "从可筛选类型里选词重发，例如「仲裁表 生存」",
        'Pick a type from the list and resend, e.g. "arbtable survival"',
    ),
    "arbi.table_no_slots": (
        "该类型未来 14 天内没有仲裁场次",
        "No arbitration slots of this type in the next 14 days",
    ),
    "arbi.table_try_another": ("换一个类型重发", "Try another type"),
    "arbi.table_last_page_one": (
        "※ 只有 {pages} 页，已显示最后一页",
        "※ Only {pages} page; showing the last one",
    ),
    "arbi.table_last_page_many": (
        "※ 只有 {pages} 页，已显示最后一页",
        "※ Only {pages} pages; showing the last one",
    ),
    "subscription.types_title": ("可蹲类型", "Watch Types"),
    "subscription.title": ("蹲 订阅", "Watch Subscription"),
    "subscription.types_header": (
        "◆ 可蹲类型（共 {count} 项，发「蹲 类型」订阅）",
        '◆ Watchable types ({count} total; send "subscribe <type>" to subscribe)',
    ),
    "subscription.not_wired_tag": ("（未接线）", " (not wired)"),
    "subscription.help_syntax": (
        "◆ 写法（蹲 类型 筛选 时长 次数 时间）",
        "◆ Syntax (subscribe <type> <filter> <duration> <hits> <time>)",
    ),
    "subscription.help_duration": (
        "· 时长\u3000永久/7天/两周/N小时…（时长和次数都不写=命中一次后取消）",
        "· Duration\u3000permanent / 7d / 2w / 12h ... (omit both duration and hits = cancel after the first hit)",
    ),
    "subscription.help_hits": (
        "· 次数\u30002次 / 两次…：命中 N 次后取消；和时长一起写时先到为准，如 蹲 裂隙 钢铁生存 7天 3次",
        "· Hits\u30002x / 3 hits: cancel after N hits; with a duration, whichever comes first, e.g. subscribe fissures steel survival 7d 3x",
    ),
    "subscription.help_time": (
        "· 时间\u3000按显示时区 {zone} 填写。22到8（22:00–次日8:00，8 点整结束）/ 0到24（全天）/ 每天19点（19:00–19:59） / 周1/3/5 23点 / 周5 22到8（含周六凌晨）",
        "· Time\u3000Use the display time zone ({zone}). 22-8 (22:00-08:00 next day, ends at 8:00 sharp) / 0-24 (all day) / daily 19 (19:00-19:59) / mon/wed/fri 23 / fri 22-8 (includes early Saturday)",
    ),
    "subscription.help_tz_note": (
        "· 切换时区后，已有订阅的小时和星期按新时区执行",
        "· Changing the display time zone applies the new zone to existing hours and weekdays",
    ),
    "subscription.help_filter": (
        "· 筛选\u3000空格分开 = 同时满足（钢铁 古纪 = 钢铁的古纪裂隙）；逗号分开 = 任一满足（钢铁,古纪）",
        "· Filter\u3000space = AND (steel lith = Steel Path Lith fissures); comma = OR (steel,lith)",
    ),
    "subscription.help_tier": (
        "· 档位\u3000T1–T6 = 古纪/前纪/中纪/后纪/安魂/全能（档位词自动按裂隙订阅），如 蹲 钢铁t5歼灭",
        "· Tier\u3000T1-T6 = Lith/Meso/Neo/Axi/Requiem/Omnia (a tier word subscribes to fissures automatically), e.g. subscribe steel t5 exterminate",
    ),
    "subscription.help_bounty": (
        "· 赏金\u3000可筛 地区+任务（如 蹲 赏金 扎里曼 高效歼灭 / 蹲 赏金 熔城 黑产）；覆盖 扎里曼/实验室/1999/熔城",
        "· Bounties\u3000filter by region + task (e.g. subscribe bounties zariman efficient exterminate / fornax racket); covers zariman/laboratories/1999/fornax",
    ),
    "subscription.help_cancel": (
        "· 取消\u3000蹲 取消（自己发起的全部；群管理员可删全群）/ 蹲 取消 裂隙 捕获（只删匹配项）",
        "· Cancel\u3000subscribe cancel (all of your own; group admins can remove the whole group) / subscribe cancel fissures capture (matching ones only)",
    ),
    "subscription.help_filter_tip": (
        "※ 筛选：空格 = 且、逗号 = 或 ——「钢铁 古纪」只蹲钢铁古纪，「钢铁,古纪」钢铁或古纪都推",
        '※ Filter: space = AND, comma = OR. "steel lith" only watches Steel Path Lith, "steel,lith" pushes Steel Path or Lith',
    ),
    "subscription.cancel_all_group": (
        "◆ 结果：已取消本群全部 {count} 条蹲订阅",
        "◆ Result: cancelled all {count} of this group's watch subscriptions",
    ),
    "subscription.cancel_all_own": (
        "◆ 结果：已取消你在本群发起的全部 {count} 条蹲订阅",
        "◆ Result: cancelled all {count} of your watch subscriptions",
    ),
    "subscription.empty_group": ("本群蹲订阅为空", "This group's watch subscriptions are empty"),
    "subscription.empty_own": (
        "你在本群发起的蹲订阅为空（他人发起的订阅需群管理员取消）",
        "Your watch subscriptions are empty (subscriptions made by others need a group admin to cancel)",
    ),
    "subscription.empty_fix": (
        "无需取消；要订阅请发「蹲 类型」，发送「蹲 帮助」查看说明",
        'Nothing to cancel; to subscribe send "subscribe <type>", or "subscribe help" for details',
    ),
    "subscription.cancel_choose_title": ("请选择要取消的订阅", "Choose a subscription to cancel"),
    "subscription.cancel_choose_row": ("· {command} {event} {rule}", "· {command} {event} {rule}"),
    "subscription.cancel_matched": (
        "◆ 结果：已取消「{label}」相关订阅 {count} 条",
        '◆ Result: cancelled {count} subscriptions matching "{label}"',
    ),
    "subscription.cancel_none_group": (
        "本群没有「{label}」相关订阅",
        'This group\'s subscriptions include none matching "{label}"',
    ),
    "subscription.cancel_none_own": (
        "你在本群发起的没有「{label}」相关订阅",
        'Your subscriptions include none matching "{label}"',
    ),
    "subscription.cancel_none_fix": (
        "检查类型 / 筛选词写法；「蹲 取消」可清空自己发起的全部订阅",
        'Check the type / filter spelling; "subscribe cancel" clears all of your own',
    ),
    "subscription.event_help": ("【蹲 {event}】{desc}{example}", "[Watch {event}] {desc}{example}"),
    "subscription.event_help_fissures_example": (
        "；示例：蹲 {event} 普通捕获,钢铁虚空生存 永久",
        "; example: subscribe {event} capture,steel void survival forever",
    ),
    "subscription.fissure_word_hint": (
        "※ 「{word}」像是裂隙筛选词——正确写法要先写类型：蹲 裂隙 {word}",
        '※ "{word}" looks like a fissure filter word - write the type first: subscribe fissures {word}',
    ),
    "subscription.unknown_type": (
        "未识别为可蹲类型「{word}」",
        'Not recognised as a watchable type: "{word}"',
    ),
    "subscription.unknown_type_fix": (
        "从可蹲类型里选一个重发；发送「蹲 帮助」查看完整说明",
        'Pick one of the watchable types and resend; send "subscribe help" for the full guide',
    ),
    "subscription.watchable_types_label": ("可蹲类型", "Watchable types"),
    "subscription.not_wired_reason": (
        "「{event}」当前无法订阅：{desc}",
        '"{event}" cannot be subscribed to right now: {desc}',
    ),
    "subscription.not_wired_fix": (
        "换一个可蹲类型；发送「蹲 帮助」查看完整说明",
        'Pick another watchable type; send "subscribe help" for the full guide',
    ),
    "subscription.push_disabled": ("本群推送功能未开启", "Push is not enabled in this group"),
    "subscription.push_disabled_fix": (
        "请管理员发送 .开启 推送 后再蹲",
        "Ask a group admin to send .enable push first",
    ),
    "subscription.arbi_no_filter": ("没有识别到仲裁筛选条件", "No arbitration filters recognized"),
    "subscription.arbi_no_filter_fix": ("请检查任务类型或评级", "Check the mission type or rating"),
    "subscription.limit_reached": (
        "本群蹲订阅已达上限（全群共享 {limit} 条）",
        "This group has reached its shared limit of {limit} watch subscriptions",
    ),
    "subscription.limit_fix": (
        "请先「蹲 取消」或「蹲 {event} 取消」清理后再试",
        'Clean up first with "subscribe cancel" or "subscribe {event} cancel", then retry',
    ),
    "subscription.duration.hits_unlimited": (
        "命中 {hits} 次后取消（不限时）",
        "cancels after {hits} (no time limit)",
    ),
    "subscription.filter_unsupported": (
        "※ ⚠ 注意：「{event}」不支持筛选，上面的「{rule}」不会生效（目前只有 裂隙 / 仲裁 支持筛选）",
        '※ ⚠ Note: "{event}" does not support filters, so "{rule}" above will have no effect (only fissures / arbitration support filters)',
    ),
    "subscription.fissure_substr_warn": (
        "※ 「{names}」按节点 / 星球名匹配，名字写错会一直收不到推送",
        '※ "{names}" is matched against node / planet names; a misspelled name will never push',
    ),
    "subscription.arbi_unknown_words": (
        "※ ⚠ 未识别的筛选词：{words}（可用：高效 / 传奇 / {types}）",
        "※ ⚠ Unrecognised filter words: {words} (available: efficient / legendary / {types})",
    ),
    "subscription.arbi_ratings_note": (
        "※ 只在评级 {ratings} 的场次推送（想全都收就别写「高效/传奇」）",
        '※ Only slots rated {ratings} are pushed (to receive all, leave out "efficient / legendary")',
    ),
    "subscription.tier_range_warn": (
        "※ ⚠ 裂隙档位只支持 T1–T6（T1古纪 / T2前纪 / T3中纪 / T4后纪 / T5安魂 / T6全能）",
        "※ ⚠ Fissure tiers only support T1-T6 (T1=Lith, T2=Meso, T3=Neo, T4=Axi, T5=Requiem, T6=Omnia)",
    ),
    "subscription.bounty_region_tip": (
        "※ 提示：赏金筛选建议带地区（扎里曼/实验室/圣所/1999/熔城），否则各地区命中都会推；例：蹲 赏金 熔城 黑产",
        "※ Tip: add a region to bounty filters (zariman / laboratories / sanctum / 1999 / fornax), otherwise hits in every region are pushed; e.g. subscribe bounties fornax racket",
    ),
    "subscription.event_desc.fissures": (
        "新虚空裂隙出现（支持 普通捕获,钢铁虚空生存 等筛选）",
        "New Void Fissure appears (supports filters like capture, steel survival)",
    ),
    "subscription.event_desc.plains": (
        "夜灵平野入夜（夜灵狩猎）",
        "Plains of Eidolon turns to night (Eidolon hunts)",
    ),
    "subscription.event_desc.vallis": (
        "奥布山谷温度切换（温暖 / 寒冷）",
        "Orb Vallis temperature switches (Warm / Cold)",
    ),
    "subscription.event_desc.cambion": (
        "魔胎之境派系轮换（Fass / Vome）",
        "Cambion Drift faction rotates (Fass / Vome)",
    ),
    "subscription.event_desc.earth": (
        "地球昼夜交替（白天 / 夜晚）",
        "Earth day / night cycle changes",
    ),
    "subscription.event_desc.duviri": ("双衍王境螺旋（情绪）轮换", "Duviri Spiral (mood) rotates"),
    "subscription.event_desc.baro": (
        "虚空商人巴罗抵达/离开",
        "Void Trader Baro Ki'Teer arrives / leaves",
    ),
    "subscription.event_desc.sortie": ("每日突击刷新", "Daily Sortie refreshes"),
    "subscription.event_desc.archon": ("每周执刑官猎杀刷新", "Weekly Archon Hunt refreshes"),
    "subscription.event_desc.arbitration": (
        "仲裁换场次（可筛选：高效 / 传奇 / 生存 / 防御 …）",
        "Arbitration slot changes (filters: efficient / legendary / survival / defense ...)",
    ),
    "subscription.event_desc.incursions": (
        "钢铁之路每日侵袭刷新",
        "Daily Steel Path Incursions refresh",
    ),
    "subscription.event_desc.alerts": (
        "活动型警报出现（常规警报已停用；如 Tenno 联合警报）",
        "Event alerts appear (regular alerts are retired; e.g. Tenno Unity alerts)",
    ),
    "subscription.event_desc.invasions": ("新入侵出现", "New invasion appears"),
    "subscription.event_desc.news": ("官方新闻/热修发布", "Official news / hotfix posted"),
    "subscription.event_desc.dailydeal": ("达沃每日特惠刷新", "Darvo's Daily Deal refreshes"),
    "subscription.event_desc.events": ("限时活动开始 / 结束", "Limited-time event starts / ends"),
    "subscription.event_desc.calendar": ("1999 日历换季时提醒", "1999 Calendar: new season"),
    "subscription.event_desc.incarnon": (
        "本周灵化轮换（钢铁回廊 9 周循环，周一 00:00 UTC）",
        "Weekly Incarnon rotation (Steel Path Circuit, 9-week cycle, Monday 00:00 UTC)",
    ),
    "subscription.event_desc.tenet": (
        "Ergo 信条武器库存与元素加成（每 96 小时）",
        "Ergo Tenet weapon stock and element bonuses (every 96 hours)",
    ),
    "subscription.event_desc.coda": (
        "Coda 终幕武器批次轮换（A/B 两批每 96 小时）",
        "Coda weapon batch rotation (batches A/B every 96 hours)",
    ),
    "subscription.event_desc.steel": (
        "Teshin 钢精兑换周轮换（每周一 00:00 UTC，8 件循环）",
        "Teshin's Steel Essence weekly rotation (Monday 00:00 UTC, 8-item cycle)",
    ),
    "subscription.event_desc.slivers": (
        "Palladino 裂罅碎块商店每周限购重置（周一 00:00 UTC）",
        "Palladino's Riven Sliver shop weekly purchase limits reset (Monday 00:00 UTC)",
    ),
    "subscription.event_desc.bounties": (
        "赏金轮换（扎里曼/实验室/1999/熔城；可筛 地区+任务，如 熔城 黑产）",
        "Bounty rotation (Zariman / Laboratories / 1999 / Fornax; filter by region + task, e.g. fornax racket)",
    ),
    "subscription.event_desc.vault": (
        "Prime 宝库轮换（Regal Aya 兑换包）",
        "Prime Resurgence rotation (Regal Aya offers)",
    ),
    "subscription.event_desc.nightwave": (
        "午夜电波每日/每周挑战刷新",
        "Nightwave daily / weekly challenges refresh",
    ),
    "push.cetus_night": (
        "🌙 夜灵平野已入夜，{remaining}，三傻走起",
        "🌙 Night has fallen on the Plains of Eidolon, {remaining}. Time to hunt the Eidolons",
    ),
    "push.cetus_day": ("☀️ 夜灵平野天亮了", "☀️ Day has broken on the Plains of Eidolon"),
    "push.vallis_warm": ("温暖（可采矿）", "Warm (good for mining)"),
    "push.vallis_cold": ("寒冷（热美亚）", "Cold (Thermia Fractures)"),
    "push.vallis_switch": (
        "🌡️ 奥布山谷转为{state}，{remaining}",
        "🌡️ Orb Vallis turned {state}, {remaining}",
    ),
    "push.cambion_switch": (
        "🦠 魔胎之境已切换到 {state}，{remaining}",
        "🦠 Cambion Drift switched to {state}, {remaining}",
    ),
    "push.earth_day": ("白天", "day"),
    "push.earth_night": ("夜晚", "night"),
    "push.earth_switch": (
        "🌍 地球已进入{state}，{remaining}",
        "🌍 Earth is now {state}, {remaining}",
    ),
    "push.duviri_switch": (
        "🌀 双衍王境螺旋切换为{state}，{remaining}",
        "🌀 Duviri Spiral switched to {state}, {remaining}",
    ),
    "push.goal_new": ("🎯 新活动：{name}{tail}", "🎯 New event: {name}{tail}"),
    "push.goal_left": ("｜剩余 {left}", " · {left} left"),
    "push.sortie_refreshed": (
        "⚔️ 每日突击已刷新，发送「突击」查看详情",
        '⚔️ Daily Sortie has refreshed, send "sortie" for details',
    ),
    "push.archon_refreshed": (
        "👑 本周执刑官猎杀已刷新，发送「执刑官」查看",
        '👑 This week\'s Archon Hunt has refreshed, send "archon" to view',
    ),
    "push.sp_incursions": (
        "🗡️ 钢铁之路侵袭已刷新（{count} 个节点）：{names}",
        "🗡️ Steel Path Incursions refreshed ({count} nodes): {names}",
    ),
    "push.steel_rotated": (
        "🪙 钢精兑换已轮换：本周 {current}（{cost} 精华） · 下周 {next}",
        "🪙 Steel Essence shop rotated: this week {current} ({cost} Essence) · next week {next}",
    ),
    "push.sliver_reset": (
        "🪙 碎银兑换已重置（Palladino · 钢铁守望）：本周限购恢复 —— 可再购安魂遗物 / 裂罅 Mod / 安魂通牒等",
        "🪙 Riven Sliver shop reset (Palladino · Iron Wake): weekly purchase limits restored - Requiem Relics / Riven Mods / Requiem Ultimatums and more are available again",
    ),
    "push.rot_incarnon": ("🔮 灵化轮换", "🔮 Incarnon Rotation"),
    "push.rot_tenet": ("⚔ 信条库存刷新", "⚔ Tenet Stock Refresh"),
    "push.rot_coda": ("🪲 终幕轮换", "🪲 Coda Rotation"),
    "push.rot_week": ("第 {week}/{total} 周", "Week {week}/{total}"),
    "push.rot_batch_named": ("{label} 批", "Batch {label}"),
    "push.rot_batch_num": ("第 {num} 批", "Batch {num}"),
    "push.rot_current": ("库存", "Current"),
    "push.rot_valence": ("（{element} {bonus}%）", " ({element} {bonus}%)"),
    "push.rot_valence_pending": ("（效价待获取）", " (valence pending)"),
    "push.rot_message": ("{icon}（{label}）：{names}{note}", "{icon} ({label}): {names}{note}"),
    "push.vault_rotated": ("💠 Prime 宝库轮换：{names}", "💠 Prime Resurgence rotation: {names}"),
    "push.calendar_season": (
        "🗓 1999 日历轮换：{season}季（第 {year} 年）",
        "🗓 1999 Calendar rotated: {season} (Year {year})",
    ),
    "push.calendar_day": (
        "🗓 1999 今日日程（{day}）：{items}",
        "🗓 1999 schedule for today ({day}): {items}",
    ),
    "push.calendar_no_entries": ("无条目", "no entries"),
    "push.nightwave_daily": ("（每日）", " (Daily)"),
    "push.nightwave_elite": ("（精英周常）", " (Elite Weekly)"),
    "push.nightwave_weekly": ("（周常）", " (Weekly)"),
    "push.nightwave_new": (
        "📻 午夜电波新挑战（{count} 条）：{names}",
        "📻 New Nightwave challenges ({count}): {names}",
    ),
    "push.deal_row": ("{item}：{price}p （库存{stock}）", "{item}: {price}p ({stock} in stock)"),
    "push.deal_message": ("🏷️ 达沃每日特惠：\n{rows}", "🏷️ Darvo's Daily Deal:\n{rows}"),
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
    "relic.source_rotation": ("{location}（{rotations}轮）", "{location} (Rotation {rotations})"),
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
    "common.did_you_mean": ("你是不是想找", "Did you mean"),
    "farm.part_missing": ("{item} 没有「{part}」这个部件", '{item} has no "{part}" part'),
    "farm.part_missing_fix": (
        "去掉部件词或换成下面的部件后重发",
        "Drop the part word or pick one of the parts below",
    ),
    "farm.available_parts": ("可选部件", "Parts"),
    "lich.no_weapon": ("没有写武器名", "No weapon name given"),
    "lich.no_weapon_fix": (
        "按 xh 武器名 [元素] [数值] 的格式重发，例如「xh 赤毒怒雷」",
        'Resend as xh <weapon> [element] [min %], e.g. "xh Kuva Ayanga"',
    ),
    "lich.usage_text": ("xh 武器名 [元素] [数值]", "xh <weapon> [element] [min %]"),
    "lich.examples": (
        "· 示例\u3000xh 赤毒怒雷 ｜ xh 信条弧电离子枪 辐射 ｜ xh 赤毒海克 50",
        "· Examples\u3000xh Kuva Ayanga ｜ xh Tenet Arca Plasmor radiation ｜ xh Kuva Hek 50",
    ),
    "lich.elements_label": ("元素", "Elements"),
    "lich.elements_list": (
        "磁力/电击/毒素/火焰/冰冻/冲击/切割/辐射",
        "magnetic / electricity / toxin / heat / cold / impact / slash / radiation",
    ),
    "lich.known_label": ("已收录", "Known weapons"),
    "lich.known_count": (
        "{count} 个中文写法（赤毒/信条/终幕三类）",
        "{count} name entries (Kuva / Tenet / Coda)",
    ),
    "lich.title": ("玄骸拍卖", "Lich Weapon Auctions"),
    "lich.not_found": ("未找到玄骸武器「{query}」", 'Lich weapon not found: "{query}"'),
    "lich.not_found_fix": (
        "支持赤毒/信条/终幕三类，可只写后半段（如「怒雷」）；或照候选改名重发",
        'Kuva, Tenet and Coda weapons are supported; the second half alone also works (e.g. "Ayanga"), or resend using a suggestion',
    ),
    "lich.query_failed": (
        "warframe.market 查询失败：{error}",
        "warframe.market query failed: {error}",
    ),
    "lich.query_failed_fix": (
        "多为市场限速（429）或网络抖动，稍等一两分钟重试即可",
        "Usually market rate limiting (429) or a network blip; retry in a minute or two",
    ),
    "lich.filter_damage": ("伤害≥{min_dmg}%", "Damage ≥{min_dmg}%"),
    "lich.filter_ephemera": ("带幻纹", "With Ephemera"),
    "lich.no_listings": (
        "◆ 原因：该武器当前没有挂单（冷门武器挂单少，可过段时间再看）",
        "◆ Reason: this weapon has no listings right now (niche weapons have few; check back later)",
    ),
    "lich.no_listings_fix": (
        "※ ⚠ 怎么改：过段时间重发；或换一把同系列武器查",
        "※ ⚠ How to fix: try again later, or check another weapon of the same line",
    ),
    "lich.no_matching_listings": (
        "◆ 原因：暂无符合条件的挂单{filter}",
        "◆ Reason: no listings match{filter}",
    ),
    "lich.no_matching_filter": ("（筛选：{filters}）", " (filter: {filters})"),
    "lich.no_matching_fix": (
        "※ ⚠ 怎么改：去掉元素 / 数值 / 幻纹筛选词，或放宽数值下限后重发",
        "※ ⚠ How to fix: drop the element / value / ephemera filters, or lower the minimum, then resend",
    ),
    "lich.no_category_title": (
        "{name} 玄骸拍卖（市场无此类目）",
        "{name} Lich Weapon Auctions (No Market Category)",
    ),
    "lich.no_category_reason": (
        "◆ 原因：warframe.market 没有「{name}」的拍卖类目",
        '◆ Reason: warframe.market has no auction category for "{name}"',
    ),
    "lich.no_category_note": (
        "◆ 说明：这不是识别失败——中文名已正常匹配到 {slug}，是市场侧没这个类目（已逐把核对全部 {total} 把玄骸武器：{has} 把有挂单、{missing} 把没有）",
        "◆ Note: this is not a recognition failure — the name matched {slug}; the market simply has no such category (all {total} lich weapons checked: {has} have listings, {missing} do not)",
    ),
    "lich.alternatives": ("◆ 替代路径", "◆ Alternatives"),
    "lich.alt_same_line": (
        "· 换一把同系列\u3000发「{example}」",
        '· Try another weapon of the same line\u3000send "{example}"',
    ),
    "lich.alt_site": (
        "· 网站自查\u3000warframe.market/zh-hans/auctions/search?type={kind}&weapon_url_name={slug}",
        "· Check the site\u3000warframe.market/auctions/search?type={kind}&weapon_url_name={slug}",
    ),
    "lich.alt_trade": (
        "· 游戏内交易\u3000这类武器（全部终幕 + 部分近战{sibling}）只能游戏内交易频道收",
        "· In-game trading\u3000these weapons (all Coda + some melee {sibling}) can only be bought in the trade chat",
    ),
    "lich.line_sister": ("信条", "Tenet"),
    "lich.line_lich": ("赤毒", "Kuva"),
    "lich.line_coda": ("终幕", "Coda"),
    "wiki.no_keyword": ("没有写关键词", "No keyword given"),
    "wiki.no_keyword_fix": (
        "按 wiki 关键词 的格式重发，例如「wiki 夜灵平原」",
        'Resend as "wiki <keyword>", e.g. "wiki Plains of Eidolon"',
    ),
    "wiki.usage_text": (
        "wiki 关键词（本地词库优先，未命中给搜索链接）",
        "wiki <keyword> (local lexicon first; a search link if nothing matches)",
    ),
    "wiki.title": ("wiki 直达", "Wiki Link"),
    "wiki.kind_mode": ("玩法", "Game mode"),
    "wiki.not_indexed": ("本地词库未收录「{query}」", '"{query}" is not in the local lexicon'),
    "wiki.search_en_hint": (
        "未找到对应的英文名，请在维基搜索页输入英文关键词。",
        "No English name found. Enter English keywords on the wiki search page.",
    ),
    "wiki.search_link_fix": (
        "点下方链接前往维基搜索，或换官方中文／英文名重发",
        "Open the link below to search the wiki, or resend with the official name",
    ),
    "wiki.note_label": ("提示", "Note"),
    "translate.no_query": ("没有写要翻译的名称", "No name to translate"),
    "translate.no_query_fix": (
        "按 翻译 名称 的格式重发，例如「翻译 腐蚀投射」",
        'Resend as "translate <name>", e.g. "translate Corrosive Projection"',
    ),
    "translate.usage_text": (
        "翻译 腐蚀投射 ／ 翻译 Corrosive Projection（中英双向；只查名称类词条）",
        "translate 腐蚀投射 / translate Corrosive Projection (Chinese-English both ways; names only)",
    ),
    "translate.title": ("名称翻译", "Name Translation"),
    "translate.candidates": (
        "未找到精确匹配「{query}」，相近候选：",
        'No exact match for "{query}", close candidates:',
    ),
    "translate.not_found": (
        "未找到「{query}」（未收录该名称）",
        '"{query}" not found (name not indexed)',
    ),
    "translate.not_found_fix": (
        "改用官方中文或英文全名再试",
        "Try again with the full official Chinese or English name",
    ),
    "valence.unknown_element": (
        "无法识别的元素：{e1}/{e2}（支持：电击 / 火焰 / 冰冻 / 毒素）",
        "Unrecognised element: {e1}/{e2} (supported: electricity / heat / cold / toxin)",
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
    "button.send_example": ("照示例发", "Send example"),
    "market.example_cmd": ("wm 母牛 蓝图", "wm Mesa Prime Blueprint"),
    "market.set_parts_timeout": (
        "WM 套装部件查询超时，请稍后重试",
        "WM set parts request timed out. Try again later",
    ),
    "market.set_parts_unavailable": (
        "WM 套装部件表暂不可用，请稍后重试",
        "WM set parts are unavailable. Try again later",
    ),
    "market.part_missing": ("「{name}」没有「{part}」这个部件", '"{name}" has no "{part}" part'),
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
    "button.number": ("{number}号", "#{number}"),
    "button.price_trend": ("价格趋势", "Price Trend"),
    "button.relic_source": ("所属遗物", "Relic"),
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
    "riven.veiled_unknown": ("没有这个未开紫卡类别", "No such unrevealed riven category"),
    "riven.veiled_unknown_fix": (
        "改用：近战/步枪/霰弹枪/手枪/曲翼/组合枪/Zaw/守护",
        "Use: melee / rifle / shotgun / pistol / archgun / kitgun / zaw / companion",
    ),
    "riven.veiled_title": ("未开紫卡 · {label}", "Unrevealed Riven · {label}"),
    "riven.veiled_note": (
        "※ 未开紫卡只有「武器类别」没有具体武器名；加类别看别的：wr 未开",
        '※ Unrevealed rivens only have a weapon category, no weapon name; add a category to see others: "wr unrevealed"',
    ),
    "riven.unknown_filter": (
        "无法识别紫卡筛选词：「{words}」",
        'Unrecognized riven filter: "{words}"',
    ),
    "riven.unknown_filter_fix": (
        "检查负词条写法后重发；可使用卡面全称或短名，英文不区分大小写",
        "Check how the negative stat is written and resend; full in-game names or short names both work, case-insensitive",
    ),
    "riven.no_weapon_fix": (
        "按 wr 武器名 [筛选词] 的格式重发，例如「wr 绝路 暴击」",
        'Resend as wr <weapon> [filters], e.g. "wr Rubico Critical Chance"',
    ),
    "riven.usage_text": (
        "wr 武器名 [最新|离线] [r槽/-槽/角槽] [1000p] [零洗/低洗/废洗/N洗] [词条连写如:基多暴负变焦] [2+|3+1] [-r]",
        "wr <weapon> [stats, e.g. Critical Chance] [1000p] [2+|3+1] [-r]",
    ),
    "riven.example_cmd": ("wr 绝路 暴击", "wr Rubico Critical Chance"),
    "riven.weapon_not_found": ("未找到紫卡武器「{weapon}」", 'Riven weapon not found: "{weapon}"'),
    "riven.weapon_suggest_fix": ("照候选改名重发", "Resend using one of the suggestions"),
    "riven.weapon_not_found_fix": (
        "请使用英文名，或补充别名表后重发",
        "Check the spelling and resend with the weapon's English name",
    ),
    "riven.any_negative": ("任意负面", "Any negative"),
    "riven.strict_3p1": ("（3+1，不自动放宽）", " (3+1, not relaxed)"),
    "riven.filter_line": ("◆ 筛选：{filters}{suffix}", "◆ Filter: {filters}{suffix}"),
    "riven.family_base_note": (
        "※ 紫卡按家族挂单，「{asked}」已按主武器「{base}」查",
        '※ Rivens are listed per weapon family; "{asked}" was checked as its base weapon "{base}"',
    ),
    "riven.fuzzy_note": ("※ 「{raw}」按「{matched}」查询", '※ "{raw}" was checked as "{matched}"'),
    "riven.offline_included": (
        "※ 含 {count} 条离线挂单（已排在在线之后）",
        "※ Includes {count} offline listing(s) (ranked after online ones)",
    ),
    "riven.relaxed_offline": (
        "※ 完全符合词条的挂单卖家目前都不在线，已按 在线优先 → 价格升序 列出",
        "※ Sellers of exact-match listings are all offline; sorted online first, then price ascending",
    ),
    "riven.relaxed_loose": (
        "※ 没有完全符合条件的挂单，以上按词条命中率与价格给出最接近选项",
        "※ No listing matches exactly; the closest options by stat match and price are shown",
    ),
    "button.disposition": ("倾向", "Disposition"),
    "button.riven_ranges": ("词条范围", "Stat Ranges"),
    "rank.guide_title": ("价格排行", "Price Rankings"),
    "rank.guide_status": (
        "◆ 状态：全量价格榜单还未建立",
        "◆ Status: the full price board has not been built yet",
    ),
    "rank.guide_refresh": (
        "※ 请管理员发「排行 刷新」启动后台抓取（耗时随候选数量和行情额度变化，期间排行照常可查）",
        '※ An admin can send "rank refresh" to start the background crawl (time depends on candidates and market quota; rankings stay available meanwhile)',
    ),
    "rank.guide_after": (
        "※ 完成后：「排行」看 甲/武器/卡 三榜，「排行 分类」看 20 名完整榜",
        '※ Afterwards: "rank" shows the Warframe / Weapon / MOD boards, "rank <category>" shows the full top 20',
    ),
    "rank.refresh_title": ("排行刷新", "Rankings Refresh"),
    "rank.refresh_admin_only": (
        "只有管理员才能重抓 WM 全量排行；可发送「排行」查阅或「排行 进度」查看进度。",
        'Only admins can re-crawl the full WM rankings; send "rank" to view them or "rank progress" to check progress.',
    ),
    "rank.refresh_not_started": ("未启动抓取：{error}", "Crawl not started: {error}"),
    "rank.crawl_started": ("已启动新一轮全量抓取", "A new full crawl has started"),
    "rank.crawl_already_running": ("抓取已在进行中", "A crawl is already running"),
    "rank.counting": ("待统计", "counting"),
    "rank.refresh_status": (
        "◆ 状态：{state}（候选 {total} 项，候选数不等于联网次数；耗时看进度）",
        "◆ Status: {state} ({total} candidates; candidates are not network calls; see progress for timing)",
    ),
    "rank.progress_line": ("◆ 当前进度：{done}/{total}", "◆ Progress: {done}/{total}"),
    "rank.refresh_note": (
        "※ 抓取期间排行照常可查（显示已完成部分）；可稍后重发本指令看进度",
        "※ Rankings stay available during the crawl (completed part shown); resend this command later to check progress",
    ),
    "rank.progress_running": ("抓取进行中", "Crawl in progress"),
    "rank.progress_idle": ("当前没有抓取任务", "No crawl running"),
    "rank.progress_title": ("排行进度", "Rankings Progress"),
    "rank.progress_status": ("◆ 状态：{state}", "◆ Status: {state}"),
    "rank.unknown_category_fix": (
        "从可选分类里选一个重发；紫卡排行请发「紫卡排行」",
        'Pick one of the categories and resend; for riven rankings send "rank riven"',
    ),
    "rank.options_label": ("可选", "Options"),
    "rank.market_title": ("市场排行", "Market Rankings"),
    "rank.riven_fetch_failed": (
        "紫卡周报暂时拉取失败：{error}",
        "Weekly riven report temporarily unavailable: {error}",
    ),
    "rank.riven_retry_fix": ("稍后重发「紫卡排行」", 'Try "rank riven" again later'),
    "rank.riven_title": ("紫卡排行", "Riven Rankings"),
    "rank.de_weekly_source": ("DE 官方周报", "DE Official Weekly Report"),
    "rank.riven_pc_only_note": (
        "※ WM 现价目前仅维护 PC，可用「紫卡排行 -pc」查看。",
        '※ Live WM prices are only maintained for PC; use "rank riven -pc" to view them.',
    ),
    "rank.riven_fallback_pc": (
        "※ {plat} 周报暂不可用，本次回落 PC 官方周报。",
        "※ The {plat} weekly report is unavailable; fell back to the PC report.",
    ),
    "rank.riven_refresh_title": ("紫卡排行刷新", "Riven Rankings Refresh"),
    "rank.riven_refresh_status": (
        "◆ 状态：已强制更新 DE 官方周报",
        "◆ Status: DE official weekly report force-updated",
    ),
    "rank.riven_refresh_pc_only": (
        "◆ WM 现价：目前仅维护 PC，未启动抓取；需要时使用「紫卡排行 刷新 -pc」",
        '◆ WM live prices: only maintained for PC, no crawl started; use "rank riven refresh -pc" if needed',
    ),
    "rank.riven_refresh_admin_note": (
        "◆ WM 现价：由管理员手动拉取（「紫卡排行 刷新」或面板按钮），避免频繁触发市场限流",
        '◆ WM live prices: pulled manually by an admin ("rank riven refresh" or the panel button) to avoid market rate limits',
    ),
    "rank.riven_last_pull": ("◆ 最近一次现价：{when}", "◆ Last live-price pull: {when}"),
    "rank.riven_never": ("还没拉过", "never"),
    "rank.riven_state_started": ("已启动拉取", "Pull started"),
    "rank.riven_state_running": ("拉取已在进行中", "A pull is already running"),
    "rank.riven_state_cooldown": (
        "冷却中，未启动抓取；距上次开始及结束均需满 10 分钟后再试",
        "On cooldown, not started; wait 10 minutes after the last start and finish",
    ),
    "rank.riven_weekly_updated": (
        "◆ 周报：已强制更新 DE 官方周报",
        "◆ Weekly report: DE official weekly report force-updated",
    ),
    "rank.riven_rt_status": (
        "◆ WM 现价：{state}（目标 {total} 把，与其它行情查询共用额度；耗时看进度）",
        "◆ WM live prices: {state} (target {total} weapons; shares quota with other market queries; see progress for timing)",
    ),
    "rank.riven_collected": (
        "◆ 当前已收录：{done}/{total} 把",
        "◆ Collected so far: {done}/{total} weapons",
    ),
    "rank.riven_columns_tip": (
        "※ 拉完后「紫卡排行」各行末尾会多出「WM挂单 / 变化」两列",
        '※ Once done, "rank riven" rows gain two columns: "WM Listing / Change"',
    ),
    "rank.riven_wm_auctions_source": ("warframe.market 拍卖", "warframe.market auctions"),
    "rank.riven_wm_trades_source": (
        "warframe.market 成交（{platform}）",
        "warframe.market trades ({platform})",
    ),
    "trend.no_item_fix": (
        "按 趋势 物品名 的格式重发，例如「趋势 膛线」「趋势 绝路Prime」",
        'Resend as trend <item>, e.g. "trend Serration" or "trend Rubico Prime"',
    ),
    "trend.usage_text": ("趋势 物品名（也支持「wm趋势 物品名」）", "trend <item>"),
    "riven.auctions_card_title": ("紫卡拍卖", "Riven Auctions"),
    "trend.card_title": ("价格趋势", "Price Trend"),
    "wiki.hw_secondary_fire": ("次要射击", "Secondary Fire"),
    "wiki.hw_energy": ("能量", "Energy"),
    "wiki.hw_shield": ("护盾", "Shield"),
    "wiki.hw_affinity_share": ("经验共享", "Affinity Share"),
    "wiki.modular_note": (
        "说明：Zaw 由打击 + 握柄 + 环扣组合而成，单个部件没有独立面板；实际数值看组合后的武器",
        "Note: A Zaw is assembled from a Strike, Grip, and Link. See the assembled weapon for its stats.",
    ),
    "wiki.acquire_relic_head": ("◆ 获取 · {title}{tail}", "◆ Acquisition · {title}{tail}"),
    "wiki.acquire_partial": (
        "（部分部件，完整见 wiki）",
        " (some parts, see the wiki for the full list)",
    ),
    "wiki.acquire_relic_columns": ("\u3000部件\u3000所在遗物", "\u3000Part\u3000Relic"),
    "wiki.acquire_other_sources": ("（还有其他来源）", " (and other sources)"),
    "wiki.acquire_total_shown": (
        "◆ 获取（共 {total} 处，列前 {shown} 处）",
        "◆ Acquisition ({total} sources, top {shown} shown)",
    ),
    "wiki.acquire_top_shown": ("◆ 获取（列前 {shown} 处）", "◆ Acquisition (top {shown} shown)"),
    "wiki.acquire_count": ("◆ 获取（{shown} 处）", "◆ Acquisition ({shown} sources)"),
    "wiki.source_chance_columns": ("\u3000来源\u3000几率", "\u3000Source\u3000Chance"),
    "wiki.drop_sources_head": (
        "◆ 掉落来源（共 {count} 处，按几率排序）",
        "◆ Drop Sources ({count} total, by chance)",
    ),
    "wiki.chance_unknown": ("· {place}\u3000几率未知", "· {place}\u3000chance unknown"),
    "wiki.uses_crafting": (
        "◆ 用途 · 用于制造（共 {count} 个配方）",
        "◆ Uses · Crafting ({count} recipes)",
    ),
    "wiki.relic_rewards_head": ("◆ 奖励（三档）", "◆ Rewards (by rarity)"),
    "wiki.found_in_relics": ("◆ 所在遗物（共 {count} 个）", "◆ Found In Relics ({count} total)"),
    "wiki.relic_rarity_columns": ("\u3000遗物\u3000稀有度", "\u3000Relic\u3000Rarity"),
    "wiki.farm_plan_tip": (
        "※ 哪把能刷、去哪刷：发「刷 {item}」看整套刷取规划",
        '※ Which relics are farmable and where: send "farm {item}" for the full plan',
    ),
    "wiki.minimal_status": (
        "◆ 状态：本地资料库暂无该条目的简介",
        "◆ Status: no local summary for this entry yet",
    ),
    "wiki.minimal_footer_tip": ("※ 详见下方 wiki 页面链接", "※ See the wiki link below"),
    "wiki.effect_convert": ("{value}% 伤害转为{element}", "{value}% Damage Converted to {element}"),
    "wiki.effect_faction_mul": ("对{faction}伤害 ×{value}", "Damage to {faction} ×{value}"),
    "wiki.effect_faction_dmg": ("对{faction}伤害 {value}%", "Damage to {faction} {value}%"),
    "wiki.mod_requirements": (
        "基础容量 {base}｜ 满级 {rank}｜满级容量 {maximum}",
        "Base Drain {base}｜ Max Rank {rank}｜Max Drain {maximum}",
    ),
    "wiki.kind_warframe": ("战甲", "Warframe"),
    "wiki.kind_arcane": ("赋能", "Arcane"),
    "timers.no_data": ("暂无数据", "No data"),
    "fissure.summary_parens": ("（{parts}）", " ({parts})"),
    "baro.credits_unknown": ("?现金", "? Credits"),
    "baro.predict_title": ("奸商下期预测", "Void Trader Next Visit Forecast"),
    "baro.predict_title_est": (
        "奸商下期预测（推测）",
        "Void Trader Next Visit Forecast (Estimate)",
    ),
    "baro.predict_unavailable": (
        "预测数据不可用（缺 core/data/baro_history.json）",
        "Forecast data unavailable (core/data/baro_history.json is missing)",
    ),
    "baro.predict_refresh_hint": (
        "刷新方式：scripts/build_baro_history.py（需经 FlareSolverr 抓 wiki）",
        "Refresh with scripts/build_baro_history.py (scrapes the wiki via FlareSolverr)",
    ),
    "baro.predict_next_visit": ("◆ 下次预计到访：{date}", "◆ Next expected visit: {date}"),
    "baro.predict_last": ("上次 {date}", "Last {date}"),
    "baro.predict_sample": ("样本 {visits} 次到访", "Sample: {visits} visits"),
    "baro.predict_history": ("◆ 历史：{summary}", "◆ History: {summary}"),
    "baro.predict_candidates": (
        "◆ 候选库存（按回归度排序，推测）",
        "◆ Candidate Inventory (by return score, estimate)",
    ),
    "baro.predict_ducats": ("{amount} 杜卡德", "{amount} Ducats"),
    "baro.predict_row_meta": (
        "\u3000上次 {last} ｜ 已静默 {silent} 次（均隔 {gap}）｜ 回归度 {score}",
        "\u3000Last {last} ｜ Silent for {silent} visits (avg gap {gap}) ｜ Return score {score}",
    ),
    "baro.predict_disclaimer": (
        "※ 统计推测，不是官方预测（DE 从不公布下期库存）；口径：已静默次数 ÷ 该物品历史平均上架间隔，越接近 1 越可能回归",
        "※ Statistical estimate, not an official forecast (DE never announces the next inventory); score = visits silent ÷ the item's average gap between listings; the closer to 1, the more likely it returns",
    ),
    "baro.predict_missed_tail": (
        "；其后 {missed} 次到访未入库，已按「未上架」计入静默次数",
        "; {missed} later visits are not recorded and count as silent",
    ),
    "baro.predict_snapshot": (
        "※ 历史记录快照：{snapshot}（wiki Module:Baro/data）{tail}",
        "※ History snapshot: {snapshot} (wiki Module:Baro/data){tail}",
    ),
    "digest.steel_title": ("钢铁精华轮换", "Steel Essence Rotation"),
    "digest.steel_heading": ("◆ 钢铁精华本周轮换", "◆ Steel Essence This Week"),
    "digest.steel_currency": ("钢铁精华", "Essence"),
    "steel_path.title": ("钢铁之路", "Steel Path"),
    "steel_path.unavailable": (
        "钢铁之路轮换为外部数据源，当前数据模式下不可用。",
        "Steel Path rotation comes from an external data source and is unavailable in the current data mode.",
    ),
    "steel_path.fissure_tip": (
        "可用「裂隙 钢铁」查看钢铁之路裂隙。",
        'Use "fissure steel" to view Steel Path fissures.',
    ),
    "steel_path.reward_line": (
        "当前侵袭奖励：{reward}\u3000剩余 {remaining}",
        "Current incursion reward: {reward}\u3000{remaining} left",
    ),
    "steel_path.rotation_title": ("钢铁之路轮换", "Steel Path Rotation"),
    "steel_path.no_incursions": ("暂无侵袭数据", "No incursion data"),
    "steel_shop.missing": (
        "兑换表缺失：core/data/de/steel_shop.json",
        "Shop table missing: core/data/de/steel_shop.json",
    ),
    "sliver_shop.missing": (
        "兑换表缺失：core/data/de/palladino_shop.json",
        "Shop table missing: core/data/de/palladino_shop.json",
    ),
    "invasions.synth_note": (
        "※ 合成译名（官方无对应文案，按官方基名合成）：{names}",
        "※ Synthesized names (no official text; built from the official base name): {names}",
    ),
    "bounty.rounds_prefix": ("各档轮次 ", "Rounds "),
    "bounty.rot_current": ("本轮轮换", "Current Rotation"),
    "bounty.rot_bond": ("债券轮换", "Bond Rotation"),
    "bounty.rot_mod": ("MOD 轮换", "Mod Rotation"),
    "bounty.rot_parts": ("部件轮换", "Parts Rotation"),
    "bounty.rot_line_with_rot": ("\u3000{name}（{rot}）：{head}", "\u3000{name} ({rot}): {head}"),
    "bounty.rot_line": ("\u3000{name}：{head}", "\u3000{name}: {head}"),
    "bounty.oracle_note": (
        "※ 当前点位赏金来自 browse.wf Oracle",
        "※ Current location bounties from browse.wf Oracle",
    ),
    "bounty.oracle_note_ostrons": (
        "※ 当前点位赏金来自 browse.wf Oracle，蓝字 = 快速任务",
        "※ Current location bounties from browse.wf Oracle (blue = quick tasks)",
    ),
    "bounty.tents_default_note": (
        "※ 以上为当前赏金点位（按 DE 世界种子推算，与游戏内一致）",
        "※ The above are the current bounty locations (derived from the DE world seed, matches the game)",
    ),
    "bounty.heist_note_same": (
        "※ 抢劫不在 DE 赏金轮换下发里，上列为官方导出的抢劫奖励池（A/B/C 三轮相同）",
        "※ Heists are not part of DE's bounty rotation; the list above is the official exported heist reward pool (rounds A/B/C are identical)",
    ),
    "bounty.heist_note_merged": (
        "※ 抢劫不在 DE 赏金轮换下发里，上列为官方导出的抢劫奖励池（A/B/C 合并）",
        "※ Heists are not part of DE's bounty rotation; the list above is the official exported heist reward pool (A/B/C combined)",
    ),
    "bounty.region_not_found": (
        "未找到对应地区赏金。当前有赏金的板：{boards}",
        "No bounties found for that region. Boards with bounties: {boards}",
    ),
    "bounty.community_observed_note": (
        "※ 「社区观测」档 DE 不下发、轮次无从得知，上列为 A/B/C 全部轮次；深矿任务在 解放小动物／企业重组／花园除草 间轮换（DE 不下发当前是哪一档），社区版另含金星资源 ×20，官方钢铁表不含资源项",
        '※ "Community-observed" tiers are not sent by DE and their round is unknown, so all A/B/C rounds are listed; Deep Mines missions rotate between Free the Critters / Corporate Restructuring / Weeding the Garden (DE does not say which one is current); the community version also includes Venus resources x20, while the official Steel Path table has no resource entries',
    ),
    "bounty.overview_legend": (
        "※ ▣ 部件/蓝图\u3000★ MOD\u3000轮换行只列高价值奖励",
        "※ ▣ Parts/Blueprints\u3000★ Mods\u3000the rotation line lists high-value rewards only",
    ),
    "bounty.overview_detail_tip": (
        "※ 发「赏金 地球」「赏金 扎里曼」「赏金 熔城」等看该地区各档完整奖励",
        '※ Send "bounty earth", "bounty zariman", "bounty fornax" etc. for the full rewards of each tier',
    ),
    "acrichis.when_parens": ("（{when}）", " ({when})"),
    "acrichis.pending_suffix": ("（货单待获取）", " (Inventory Pending)"),
    "acrichis.pending_status": (
        "◆ 本周货单待获取，下表仅为候选池",
        "◆ This week's inventory is pending; the table below is only the candidate pool",
    ),
    "acrichis.stale_suffix": ("（货单待更新）", " (Inventory Outdated)"),
    "acrichis.pool_empty": (
        "◆ 商品池：暂无数据（ExportVendors 取不到）",
        "◆ Item pool: no data (ExportVendors unavailable)",
    ),
    "acrichis.stale_check_ingame": (
        "※ ⚠ 本周 5 件货单已过期未更新，请以游戏内 Acrithis 为准",
        "※ ⚠ This week's 5-item inventory is outdated; check Acrithis in game",
    ),
    "acrichis.vendor_title": ("{vendor}", "{vendor}"),
    "acrichis.pool_title": ("{vendor}商品池", "{vendor} Item Pool"),
    "acrichis.status_stale": (
        "◆ 状态：本周货单已过期未更新，下表仅为候选池",
        "◆ Status: This week's inventory is outdated; the table below is only the candidate pool",
    ),
    "acrichis.status_pool": (
        "◆ 状态：候选池与权重（DE 不下发本周实际货单）",
        "◆ Status: Candidate pool and weights (DE does not send this week's actual inventory)",
    ),
    "acrichis.daily_slots": (
        "◆ 每日槽：另有 {count} 件（船装装饰 / 拍照场景 / 小队增益，每日轮换）",
        "◆ Daily slots: {count} more (ship decor / photo scenes / squad boosts, rotating daily)",
    ),
    "acrichis.weekly_pool": (
        "◆ 周常池（每个槽位每周期出 1 件）",
        "◆ Weekly pool (1 item per slot each cycle)",
    ),
    "acrichis.pool_columns": ("\u3000商品\u3000权重", "\u3000Item\u3000Weight"),
    "acrichis.stale_pool_note": (
        "※ ⚠ 本周 5 件货单已过期未更新，上面只是候选池 —— 本周实际在卖什么请以游戏内 Acrithis 为准",
        "※ ⚠ This week's 5-item inventory is outdated; the list above is only the candidate pool — check Acrithis in game for what is actually on sale",
    ),
    "acrichis.random_price_note": (
        "※ 价格每周期随机 roll，DE 不下发本周实际货单；上表是池子与权重，本周实际 5 件以游戏内 Acrithis 为准",
        "※ Prices are rolled randomly each cycle and DE does not send the actual inventory; the table is the pool and weights; check Acrithis in game for this week's 5 items",
    ),
    "descendia.no_key_note": (
        "※ 官方无简中、保留内部代码：{codes}",
        "※ English names unavailable for the following codes: {codes}",
    ),
    "calendar.synth_note": (
        "※ 合成译名（官方无对应文案，按同族官方格式产出）：{names}",
        "※ Synthesized names (no official text; built in the same official format): {names}",
    ),
    "calendar.nokey_note": (
        "※ 缺少简中词条，显示可用名称：{names}",
        "※ English text unavailable for: {names}",
    ),
    "market.atragraph_tag": ("墨染", "Atragraph"),
    "resurgence.unnamed_note": (
        "※ {count} 件官方简中词表未收录，按资产路径显示（标「未收录」）",
        '※ {count} item(s) missing from the official name list, shown by asset path (marked "unlisted")',
    ),
    "resurgence.opens_in": ("{duration} 后开启", "{duration}"),
    "resurgence.title": ("御品阿耶精华", "Prime Resurgence"),
    "resurgence.data_unavailable": ("数据暂不可用", "Data temporarily unavailable"),
    "resurgence.vault_list_title": ("Prime 出库清单", "Prime Vault List"),
    "resurgence.vault_list_current": ("Prime 出库清单（本期）", "Prime Vault List (Current)"),
    "resurgence.group_heading": ("◆ {label}（{count}）", "◆ {label} ({count})"),
    "resurgence.group_warframe": ("Prime 战甲", "Prime Warframes"),
    "resurgence.group_weapon": ("Prime 武器", "Prime Weapons"),
    "resurgence.group_companion": ("Prime 守护 / 同伴", "Prime Companions"),
    "resurgence.vaulted_relics_heading": (
        "◆ 出库遗物（{count}，瓦奇娅处用阿耶精华兑换）",
        "◆ Vaulted Relics ({count}, buy with Aya from Varzia)",
    ),
    "resurgence.relic_parts_unlisted": (
        "· 部件\u3000遗物表未收录（发「遗物 名称」查询）",
        '· Parts\u3000Not in the relic table (send "relic <name>" to look up)',
    ),
    "resurgence.other_more": (" 等 {count} 件", " and {count} items in total"),
    "resurgence.other_note": (
        "※ 另有装饰 / 组合包：{names}{more}（不能用遗物刷取；发「阿耶」看带价格的完整兑换表）",
        '※ Also decor / bundles: {names}{more} (not obtainable from relics; send "varzia" for the full priced list)',
    ),
    "resurgence.vault_empty": (
        "◆ 出库：本期没有出库的 Prime 道具",
        "◆ Vault: no Prime items leaving the vault this rotation",
    ),
    "resurgence.vault_note_relics": (
        "※ 战甲 / 武器 / 守护为整套名；遗物部件取自遗物掉落表快照，单件出处发「遗物 名称」查询",
        '※ Warframes / weapons / companions are full-set names; relic parts come from a drop-table snapshot, send "relic <name>" for a single part',
    ),
    "resurgence.vault_note_sets": (
        "※ 均为整套（不含部件）；部件与出处发「遗物 名称」查询",
        '※ Full sets only (no parts); send "relic <name>" for parts and sources',
    ),
    "riven.veiled_wm_title": ("未开紫卡 · warframe.market", "Unrevealed Rivens · warframe.market"),
    "riven.veiled_wm_empty": (
        "※ 未取到未开紫卡的实时成交（稍后再试）",
        "※ Could not fetch live trades for unrevealed rivens (try again later)",
    ),
    "riven.veiled_wm_heading": (
        "◆ 未开紫卡 · warframe.market 实时成交（48h）",
        "◆ Unrevealed Rivens · live warframe.market trades (48h)",
    ),
    "riven.veiled_wm_heading_median": (
        "◆ 未开紫卡 · warframe.market 实时成交（48h 中位）",
        "◆ Unrevealed Rivens · live warframe.market trades (48h median)",
    ),
    "riven.veiled_wm_columns": (
        "\u3000类别\u3000当前中位\u3000最低\u3000最高",
        "\u3000Type\u3000Median\u3000Low\u3000High",
    ),
    "riven.veiled_wm_tip": (
        "※ 加类别看具体卖家：wr 手枪未开（也认 近战/步枪/霰弹/曲翼/组合枪/Zaw/守护）",
        "※ Add a type to see sellers: wr pistol unrevealed (also melee/rifle/shotgun/archgun/kitgun/zaw/companion)",
    ),
    "riven.veiled_prices_title": ("未开紫卡 · 各类别行情", "Unrevealed Rivens · Prices by Type"),
    "riven.trends_columns": (
        "\u3000武器\u30000洗中位\u30000洗热度\u3000已洗中位\u3000已洗热度\u3000参考价",
        "\u3000Weapon\u3000Unrolled Median\u3000Unrolled Pop\u3000Rerolled Median\u3000Rerolled Pop\u3000Ref Price",
    ),
    "riven.trends_columns_now": ("\u3000WM挂单\u3000变化", "\u3000WM Listing\u3000Change"),
    "riven.trends_now_prompt": (
        "※ 大更后价格波动大时，管理员可发「紫卡排行 刷新」拉一次 WM 现价对比（重抓保护 10 分钟，耗时看进度）",
        '※ When prices swing after a big update, an admin can send "rank riven refresh" to pull live WM prices for comparison (10-minute re-crawl guard; progress shown while running)',
    ),
    "riven.trends_pulled_at": (" {when}", " at {when}"),
    "riven.trends_now_note": (
        "※ WM挂单 = 管理员{pulled} 手动拉取的挂单最低 20 条中位；变化 = 对比周报参考价（挂单价≠成交价，±{flat}% 内记 ≈，看大幅偏离即可）",
        "※ WM Listing = median of the 20 lowest listings, pulled manually by an admin{pulled}; Change = vs. the weekly-report reference price (listing price != trade price; within ±{flat}% counts as ≈, only large deviations matter)",
    ),
    "riven.cat_melee": ("近战", "Melee"),
    "riven.cat_pistol": ("手枪", "Pistol"),
    "riven.cat_rifle": ("步枪", "Rifle"),
    "riven.cat_shotgun": ("霰弹枪", "Shotgun"),
    "riven.cat_archgun": ("空战", "Archgun"),
    "riven.cat_kitgun": ("组合枪", "Kitgun"),
    "riven.cat_zaw": ("Zaw", "Zaw"),
    "riven.cat_veiled": ("未开", "Unrevealed"),
    "riven.cat_primary": ("主武", "Primary"),
    "riven.cat_secondary": ("副武", "Secondary"),
    "riven.weekly_sort_note": (
        "※ 0洗与已洗并列展示，按本周成交热度（≈7 天销量）降序；参考价为两者较低的中位价",
        "※ Unrolled and rerolled are shown side by side, sorted by this week's trade popularity (~7-day sales) descending; Ref Price is the lower of the two medians",
    ),
    "riven.weekly_full_list_tip": (
        "※ 完整榜：「紫卡排行 近战/步枪/霰弹枪/手枪/主武/副武/空战/组合枪/Zaw/未开」｜未开紫卡实时价（warframe.market 成交）：「紫卡排行 未开」",
        '※ Full lists: "rank riven melee/rifle/shotgun/pistol/primary/secondary/archgun/kitgun/zaw/unrevealed"｜Live unrevealed riven prices (warframe.market trades): "rank riven unrevealed"',
    ),
    "riven.weekly_fetched_note": (
        "※ DE 官方周报（每周一更新），抓取于 {when}",
        "※ DE official weekly report (updated every Monday), fetched {when}",
    ),
    "riven.time_unknown": ("时间未知", "at an unknown time"),
    "riven.trends_title": ("紫卡热度排行榜", "Riven Trends"),
    "riven.trends_cat_title": ("紫卡热度·{cat}", "Riven Trends: {cat}"),
    "riven.trends_page_next": (
        "※ 页码:{page}/{pages}\u3000使用「紫卡排行 {cat} -{next_page}」查看下一页",
        '※ (Page {page}/{pages}) send "rank riven {cat} -{next_page}" for the next page',
    ),
    "riven.trends_page_last": (
        "※ 页码:{page}/{pages}\u3000已是最后一页",
        "※ (Page {page}/{pages}) last page",
    ),
    "riven.trends_unknown_cat": (
        "未知分类「{cat}」。可用：近战/步枪/霰弹枪/手枪/主武/副武/空战/组合枪/Zaw/未开",
        'Unknown category "{cat}". Available: melee/rifle/shotgun/pistol/primary/secondary/archgun/kitgun/zaw/unrevealed',
    ),
    "riven.trends_no_records": (
        "DE 本周数据里该分类暂无成交记录",
        "No trade records for this category in this week's DE data",
    ),
    "riven.veiled_wm_source_note": (
        "※ 来源：warframe.market 未开紫卡条目的实时成交统计（DE 周报口径滞后且偏高，已弃用）",
        "※ Source: live trade stats of unrevealed rivens on warframe.market (the DE weekly figures lag and run high, so they are no longer used)",
    ),
    "riven.trends_total_header": (
        "◆ 共 {total} 种 · 按首要 0洗热度降序（次要：已洗热度）",
        "◆ {total} total · sorted by unrolled popularity, descending (then rerolled popularity)",
    ),
    "riven.trends_veiled_columns": (
        "\u3000类别\u3000中位\u3000热度\u3000参考价",
        "\u3000Type\u3000Median\u3000Pop\u3000Ref Price",
    ),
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
    "relic_list.special_channels": ("\u3000特殊渠道：{items}", "\u3000Special channels: {items}"),
    "relic_list.suggested_farming": ("\u3000推荐刷取：", "\u3000Suggested farming: "),
    "relic_list.tier_page_footer": (
        "※ 第{page}/{pages}页，加 -2 / -3 翻页；查某个遗物的奖励与出处用「遗物 名称」",
        '※ (Page {page}/{pages}) add -2 / -3 to flip pages; send "relic <name>" for a relic\'s rewards and sources',
    ),
    "lich.status_offline": ("离线", "Offline"),
    "parts.suggested_farming": ("※ 推荐刷取（{tier}）：", "※ Suggested farming ({tier}): "),
    "farm.no_open_fissures": (
        "◆ 现在能开的裂隙（{tiers}）：当前没有，可用「蹲 裂隙 {first_tier}」等它刷出来",
        '◆ Open fissures ({tiers}): none right now; use "sub fissure {first_tier}" to get notified',
    ),
    "baro.credits_wan": ("{value}万现金", "{value}0k Credits"),
    "baro.credits_exact": ("{value}现金", "{value} Credits"),
    "bounty.level_single": ("{level}级", "Lv {level}"),
    "bounty.level_range": ("{low}-{high}级", "Lv {low}-{high}"),
    "bounty.vault_tier_1": ("1 级隔离库赏金", "Isolation Vault Tier 1"),
    "bounty.vault_tier_2": ("2 级隔离库赏金", "Isolation Vault Tier 2"),
    "bounty.vault_tier_3": ("3 级隔离库赏金", "Isolation Vault Tier 3"),
    "bounty.solaris_sp_name": ("{place}（{hard}）", "{place} ({hard})"),
    "riven.veiled_type_melee": ("近战未开紫卡", "Melee Riven Mod (Veiled)"),
    "riven.veiled_type_rifle": ("步枪未开紫卡", "Rifle Riven Mod (Veiled)"),
    "riven.veiled_type_shotgun": ("霰弹枪未开紫卡", "Shotgun Riven Mod (Veiled)"),
    "riven.veiled_type_pistol": ("手枪未开紫卡", "Pistol Riven Mod (Veiled)"),
    "riven.veiled_type_archgun": ("空战未开紫卡", "Archgun Riven Mod (Veiled)"),
    "riven.veiled_type_zaw": ("Zaw 未开紫卡", "Zaw Riven Mod (Veiled)"),
    "riven.veiled_type_kitgun": ("组合枪未开紫卡", "Kitgun Riven Mod (Veiled)"),
    "riven.veiled_type_robotic": ("守护未开紫卡", "Companion Weapon Riven Mod (Veiled)"),
    "riven.veiled_type_amalgam": ("融合未开紫卡", "Amalgam Riven Mod (Veiled)"),
    "riven.veiled_type_fallback": ("{key}未开紫卡", "{key} Riven Mod (Veiled)"),
    "wiki.field_category": ("◆ 类别：{value}", "◆ Category: {value}"),
    "wiki.field_command": ("◆ 查询：{value}", "◆ Command: {value}"),
    "api.source_de_ws": ("DE 世界状态", "DE world state"),
    "api.source_flaresolverr": ("FlareSolverr（CF 绕过代理）", "FlareSolverr (CF bypass proxy)"),
    "api.source_de_api": ("DE 官方接口", "The DE official API"),
    "api.source_riven_weekly": ("DE 官方紫卡周报", "The DE official Riven weekly report"),
    "api.source_huiji": ("灰机 wiki", "Huiji wiki"),
    "api.source_valence": ("Warframe wiki（言录使数据）", "Warframe wiki (Acrithis data)"),
    "api.source_disposition": (
        "Warframe wiki（紫卡倾向表）",
        "Warframe wiki (Riven disposition table)",
    ),
    "api.source_upstream": ("上游接口", "The upstream API"),
    "api.error_not_open": (
        "{src} 接口不存在或暂未开放，请稍后再试",
        "{src} endpoint does not exist or is not open yet, please try again later",
    ),
    "api.error_http_403": (
        "{src} 拒绝访问（HTTP 403），请联系管理员检查数据源连接",
        "{src} denied access (HTTP 403), please ask an admin to check the data source connection",
    ),
    "api.error_http_429": (
        "{src} 请求受限（HTTP 429），请稍后再试",
        "{src} is rate-limiting requests (HTTP 429), please try again later",
    ),
    "api.error_http_5xx": (
        "{src} 服务异常（HTTP {status}），请稍后重发一次",
        "{src} service error (HTTP {status}), please resend in a moment",
    ),
    "api.error_http_4xx": (
        "{src} 请求失败（HTTP {status}），请联系管理员检查数据源配置",
        "{src} request failed (HTTP {status}), please ask an admin to check the data source config",
    ),
    "api.error_timeout": (
        "{src} 请求超时，请稍后重发一次",
        "{src} request timed out, please resend in a moment",
    ),
    "api.error_unavailable": (
        "{src} 暂时不可用（连接或响应异常），请稍后重发一次",
        "{src} is temporarily unavailable (connection or response error), please resend in a moment",
    ),
    "api.error_generic": (
        "上游接口暂时不可用，请稍后再试",
        "The data source is temporarily unavailable, please try again later",
    ),
    "api.external_only_arbitration": (
        "仲裁实时源（10o.io）停摆。\n替代指令：\n- 仲裁：查看当前与下一小时任务\n- 仲裁表：查看完整排期表\n- 仲裁 生存：按任务类型筛选",
        "The live Arbitration data source (10o.io) is down.\nAlternatives:\n- arbitration: current and next-hour missions (now from the arbi.wf.wiki fixed schedule)\n- arbtable: the full weekly schedule\n- arbitration survival: filter by mission type",
    ),
    "api.external_only_steel_path": (
        "钢铁之路轮换依赖外部数据源，直连模式下暂不可用。\n替代指令：\n- 侵袭：当前钢铁之路侵袭\n- 裂缝 钢铁：钢铁之路裂缝\n- 仲裁：仲裁任务",
        "Steel Path rotation needs an external data source, which is not available in direct DE mode.\nAlternatives:\n- incursions: current Steel Path Incursions\n- fissures steelpath: Steel Path fissures\n- arbitration: Steel Path Arbitration missions",
    ),
    "api.plugin_quota_busy": (
        "warframe.market 请求额度繁忙，请稍后再试",
        "warframe.market request quota is busy, please try again later",
    ),
    "api.plugin_rate_limit": (
        "warframe.market 限速，请稍后再试",
        "warframe.market is rate-limiting requests, please try again later",
    ),
    "api.plugin_parts_unavailable": (
        "WM 部件表暂不可用，请稍后再试",
        "WM set parts are temporarily unavailable, please try again later",
    ),
    "api.plugin_wm_rejected": (
        "WM 请求被拒绝，请联系管理员",
        "warframe.market rejected the request, please contact an admin",
    ),
    "api.plugin_wm_redirect": (
        "WM 重定向已拒绝，请联系管理员",
        "warframe.market redirected the request, please contact an admin",
    ),
    "api.plugin_closing": (
        "插件正在重载或关闭，请稍后再试",
        "The plugin is reloading or shutting down, please try again shortly",
    ),
    "api.plugin_restricted_net": (
        "自填地址指向受限网络，未发送请求",
        "The configured address points to a restricted network, request not sent",
    ),
    "api.plugin_bad_shape": (
        "数据源返回结构异常，请稍后再试",
        "The data source returned an unexpected response, please try again later",
    ),
    "api.plugin_ws_403": (
        "DE 世界状态访问被拒绝（HTTP 403），请联系管理员",
        "DE world state access was denied (HTTP 403), please contact an admin",
    ),
    "api.plugin_ws_bad_shape": (
        "DE 世界状态返回异常，请稍后再试",
        "DE world state returned an unexpected response, please try again later",
    ),
    "api.plugin_ws_parse_fail": (
        "世界状态这一段解析失败，其余功能不受影响，请稍后再试",
        "That part of the world state failed to parse, other features are unaffected, please try again later",
    ),
    "api.plugin_ws_unavailable": (
        "世界状态暂时不可用，请稍后再试",
        "World state data is temporarily unavailable, please try again later",
    ),
    "api.plugin_rank_protected": (
        "价格排行刷新保护中，请在本轮结束 30 分钟后再试",
        "Price ranking refresh is protected, please try again 30 minutes after the current round ends",
    ),
    "api.plugin_stat_convert_fail": (
        "部分词条无法完整转换为市场查询",
        "Some stats cannot be fully converted into a market query",
    ),
    "api.plugin_flaresolverr": (
        "FlareSolverr 代理不可用，请稍后再试",
        "The CF bypass proxy is unavailable, please try again later",
    ),
    "api.plugin_wiki": (
        "wiki 数据源暂时不可用，请稍后再试",
        "The wiki data source is temporarily unavailable, please try again later",
    ),
    "wiki.field_type": ("◆ 类型：{value}", "◆ Type: {value}"),
    "wiki.field_polarity": ("◆ 极性：{value}", "◆ Polarity: {value}"),
    "wiki.field_requirements": ("◆ 需求：{value}", "◆ Requirements: {value}"),
    "wiki.field_rarity": ("◆ 稀有度：{value}", "◆ Rarity: {value}"),
    "wiki.field_max_rank": ("◆ 满级：{value}", "◆ Max Rank: {value}"),
    "wiki.field_effect_rank": (
        "◆ 效果（满级 {rank}）：{value}",
        "◆ Effect (Max Rank {rank}): {value}",
    ),
    "wiki.field_mastery": ("◆ 精通段位：{value}", "◆ Mastery Rank: {value}"),
    "wiki.field_crit": ("◆ 基础暴击：{value}", "◆ Base Critical: {value}"),
    "wiki.field_status": ("◆ 触发几率：{value}", "◆ Status Chance: {value}"),
    "wiki.field_fire_rate": ("◆ 射速：{value}", "◆ Fire Rate: {value}"),
    "wiki.field_desc": ("◆ 简介：{value}", "◆ Description: {value}"),
    "wiki.stat_primary": ("主武器", "Primary"),
    "wiki.stat_secondary": ("副武器", "Secondary"),
    "wiki.stat_melee": ("近战", "Melee"),
    "wiki.stat_rifle": ("步枪", "Rifle"),
    "wiki.stat_shotgun": ("霰弹枪", "Shotgun"),
    "wiki.stat_pistol": ("手枪", "Pistol"),
    "wiki.stat_warframe": ("战甲", "Warframe"),
    "wiki.stat_common": ("常见", "Common"),
    "wiki.stat_uncommon": ("罕见", "Uncommon"),
    "wiki.stat_rare": ("稀有", "Rare"),
    "wiki.stat_legendary": ("传说", "Legendary"),
    "wiki.stat_arcane": ("赋能", "Arcane"),
    "wiki.stat_primary_arcane": ("主要赋能", "Primary Arcane"),
    "wiki.stat_secondary_arcane": ("次要赋能", "Secondary Arcane"),
    "wiki.stat_melee_arcane": ("近战赋能", "Melee Arcane"),
    "riven.ocr.upgrade_preview": (
        "这是紫卡强化预览界面。请提供只显示一组数值的卡面，或手填目标强化等级与完整词条。",
        "This is a Riven upgrade preview. Send a card showing one set of values, or enter the target rank and all traits manually.",
    ),
    "riven.ocr.image_download": (
        "⚠️ 图片下载失败，请重发一次截图",
        "⚠️ Image download failed, please resend the screenshot",
    ),
    "riven.recommend.check_the_enemy_name": ("请核对敌人名称", "Check the enemy name"),
    "riven.recommend.check_the_arcane_name": ("请核对赋能名称", "Check the Arcane name"),
    "riven.recommend.arcane_rank_must_be_0": (
        "赋能等级应为 0–{max_rank}",
        "Arcane rank must be 0–{max_rank}",
    ),
    "riven.recommend.select_one_exilus_mod": ("扩展槽最多选一张 MOD", "Select one Exilus MOD"),
    "riven.recommend.check_the_exilus_mod_name": (
        "请核对扩展槽 MOD 名称",
        "Check the Exilus MOD name",
    ),
    "riven.recommend.rank_must_be_0_8": ("紫卡等级应为 0 到 8", "Rank must be 0–8"),
    "riven.recommend.use_madurai_vazarin_or_naramon": (
        "极性可填 madurai、vazarin 或 naramon",
        "Use madurai, vazarin, or naramon",
    ),
    "riven.recommend.exilus_mod": ("扩展槽", "Exilus MOD"),
    "riven.recommend.calculating_in_the_background_this_usually_takes": (
        "⏳ 正在后台计算，预计需要数十秒至数分钟。复杂灵化循环单次求解最多约 10 分钟。",
        "⏳ Calculating in the background. This usually takes seconds to a few minutes. A complex Incarnon search can take up to about 10 minutes.",
    ),
    "riven.recommend.results_are_sent_automatically_within_qq_s": (
        "QQ群的 5 分钟回复窗口内会自动发送结果，超时可重发同一条请求查询。",
        " Results are sent automatically within QQ's 5-minute group reply window. After that, resend the same request to check the result.",
    ),
    "riven.recommend.results_will_be_sent_automatically": (
        "算完后自动发送结果。",
        " Results will be sent automatically.",
    ),
    "riven.recommend.the_engine_response_was_incomplete_try_again": (
        "引擎回执不完整，请重试",
        "The engine response was incomplete. Try again.",
    ),
    "riven.recommend.standalone_engine_recommendations_unavailable": (
        "独立引擎推荐暂不可用 · {detail}",
        "Standalone engine recommendations unavailable · {detail}",
    ),
    "riven.recommend.ask_an_admin_to_enable_full_simulation": (
        "请管理员在后台「伤害引擎」启用完整模拟并连接独立引擎。",
        "Ask an admin to enable Full Simulation under Damage Engine and connect the standalone engine.",
    ),
    "riven.disposition.de_has_removed_riven_dispositions_all_weapons": (
        "◆ DE 已取消紫卡倾向：所有武器统一按 {unified}（{dots}）计算",
        "◆ DE removed dispositions: all weapons now use {unified} ({dots})",
    ),
    "riven.disposition.existing_riven_stats_are_unchanged_values_scale": (
        "◆ 已有紫卡词条不变，数值按「1.2 / 原倾向」缩放；原倾向越低涨得越多",
        '◆ Existing riven stats are unchanged; values scale by "1.2 / old disposition" — the lower the old disposition, the bigger the increase',
    ),
    "riven.disposition.biggest_increases_top_8_lowest_old_disposition": (
        "◆ 涨幅最大 Top8（原倾向最低）",
        "◆ Biggest Increases Top 8 (lowest old disposition)",
    ),
    "riven.disposition.weapon_old_disp_value_scale": (
        "\u3000武器\u3000原倾向\u3000数值缩放",
        "\u3000Weapon\u3000Old Disp.\u3000Value Scale",
    ),
    "riven.disposition.biggest_decreases_top_5_highest_old_disposition": (
        "◆ 降幅最大 Top5（原倾向最高）",
        "◆ Biggest Decreases Top 5 (highest old disposition)",
    ),
    "riven.disposition.for_one_weapon_dispo_weapon": (
        "◆ 查单把武器：紫卡倾向 武器名",
        "◆ For one weapon: dispo <weapon>",
    ),
    "riven.disposition.riven_dispositions_unified_1_2": (
        "紫卡倾向（已统一 1.2）",
        "Riven Dispositions (Unified 1.2)",
    ),
    "riven.disposition.weapon_not_found": ("未找到该武器", "Weapon not found"),
    "riven.weapon.official_hint": (
        "换官方中文名或英文名重发",
        "Check the spelling and resend with the weapon's official English name",
    ),
    "riven.weapon.suggestion_hint": ("照候选改名重发", "Resend using one of the suggestions"),
    "riven.disposition.did_you_mean": ("你是不是想找", "Did you mean"),
    "riven.disposition.riven_disposition": ("紫卡倾向", "Riven Disposition"),
    "riven.disposition.disposition": (
        "◆ {weapon}：倾向 {unified}（{dots}）｜{category}",
        "◆ {weapon}: Disposition {unified} ({dots})｜{category}",
    ),
    "riven.disposition.old_disposition_existing_riven_values": (
        "◆ 原倾向：{old_disposition} → 已有紫卡数值 ×{scale}",
        "◆ Old disposition: {old_disposition} → existing riven values ×{scale}",
    ),
    "riven.disposition.old_disposition_no_data": ("◆ 原倾向：无数据", "◆ Old disposition: no data"),
    "riven.disposition.same_family_total": (
        "◆ 同家族（共 {count} 种）",
        "◆ Same family ({count} total)",
    ),
    "riven.disposition.weapon_old_disp_value_scale_category": (
        "\u3000武器\u3000原倾向\u3000数值缩放\u3000类别",
        "\u3000Weapon\u3000Old Disp.\u3000Value Scale\u3000Category",
    ),
    "riven.disposition.riven_disposition_detail": (
        "紫卡倾向：{query}",
        "Riven Disposition: {query}",
    ),
    "riven.splice.no_riven_weapon_or_stat_found": (
        "未找到紫卡武器或词条「{query}」",
        'No riven weapon or stat found: "{query}"',
    ),
    "riven.splice.search_hint": (
        "换官方中文名、武器类（步枪/霰弹枪/手枪/空战/近战）或词条名重发",
        "Resend with the weapon's English name, a weapon class (rifle / shotgun / pistol / archgun / melee) or a stat name",
    ),
    "riven.splice.riven_splicing": ("紫卡融合", "Riven Splicing"),
    "riven.splice.weapon_scope": ("{name}（{category}）", "{name} ({category})"),
    "riven.splice.riven_splicer_recipes": ("Riven Splicer 配方", "Riven Splicer Recipes"),
    "riven.ranges.unknown_combo": ("组合「{bad_combo}」不认识", 'Unknown combo "{bad_combo}"'),
    "riven.ranges.only_3_1_3_2_1_2": (
        "组合只有 3+1- / 3+ / 2+1- / 2+（也认 2+1 / 3+1 / 2+1负 / 3+1负）。例如「词条范围 冰凇 2+1」",
        'Only 3+1- / 3+ / 2+1- / 2+ are valid (2+1 / 3+1 also work). e.g. "rivenranges Glaive Prime 2+1"',
    ),
    "riven.ranges.rivenranges_weapon_2_2_1_2_1": (
        "词条范围 武器名 [2+ / 2+1 / 2+1- / 3+ / 3+1 / 3+1-] [词条名…]",
        "rivenranges <weapon> [2+ / 2+1 / 2+1- / 3+ / 3+1 / 3+1-] [stat names…]",
    ),
    "riven.ranges.riven_stat_ranges": ("紫卡词条范围", "Riven Stat Ranges"),
    "riven.ranges.no_weapon_name_given": ("没有写武器名", "No weapon name given"),
    "riven.ranges.resend_as_rivenranges_weapon_combo_stat_names": (
        "按 词条范围 武器名 [组合] [词条名…] 的格式重发，例如「词条范围 绝路Prime」「词条范围 冰凇 3+」「词条范围 绝路 基伤 多重 毒气 3+1-」",
        'Resend as rivenranges <weapon> [combo] [stat names…], e.g. "rivenranges Rubico Prime", "rivenranges Glaive 3+", "rivenranges Rubico Damage Multishot Toxin 3+1-"',
    ),
    "riven.ranges.weapon_class_unknown_estimated_with_the_rifle": (
        "※ ⚠ 武器类别未知，按步枪基值列估算（区间可能有偏差）",
        "※ ⚠ Weapon class unknown; estimated with the rifle base column (ranges may be off)",
    ),
    "riven.ranges.riven_stat_pool": ("紫卡词条池", "Riven Stat Pool"),
    "riven.recommend.riven_reroll_suggestions": ("词条推荐", "Riven Reroll Suggestions"),
    "riven.recommend.riventraits_weapon_mode_3_1_2_1": (
        "词条推荐 武器名 [模式] [3+1- / 2+1-] [靶标参数]",
        "riventraits <weapon> [mode] [3+1- / 2+1-] [target options]",
    ),
    "riven.recommend.check_the_weapon_name": ("请核对武器名称", "Check the weapon name"),
    "riven.recommend.the_standalone_engine_does_not_support_this": (
        "· 独立引擎暂不支持这把武器",
        "· The standalone engine does not support this weapon yet",
    ),
    "riven.recommend.enable_the_standalone_engine_to_see_simulated": (
        "· 启用独立引擎后可查看模拟词条推荐。",
        "· Enable the standalone engine to see simulated trait suggestions.",
    ),
    "riven.recommend.reroll_suggestions": ("词条推荐", "Reroll suggestions"),
    "riven.recommend.check_the_weapon_name_detail": ("请核对武器名", "Check the weapon name"),
    "riven.recommend.specify_the_weapon_variant": (
        "请指定武器变体，可选 {names}",
        "Specify the weapon variant: {names}",
    ),
    "riven.recommend.reference_build": ("参考配装", "Reference build"),
    "riven.recommend.build_recommendations": ("配卡推荐", "Build recommendations"),
    "riven.recommend.loadoutrecommend_weapon_mode_target_options_melee_uses": (
        "配卡推荐 武器名 [模式] [靶标参数]。近战默认走主路线，远程灵化默认展示可用的灵化循环。附紫卡图可按实卡配装，还可加「赋能 主要·死首 5级」或「扩展槽 自动」。",
        'loadoutrecommend <weapon> [mode] [target options]. Melee uses its default route. Ranged Incarnon weapons default to the Incarnon cycle when available. Attach a Riven screenshot to build around it. You can add "arcane Primary Deadhead 5" or "exilus auto".',
    ),
    "riven.recommend.specify_a_play_mode": ("请指定使用模式", "Specify a play mode"),
    "riven.recommend.provide_all_confirmed_card_traits": (
        "请提供已确认的卡面词条",
        "Provide all confirmed card traits",
    ),
    "riven.recommend.to_edit_a_trait_send_the_full": (
        "修改词条时请直接发完整手输指令",
        "To edit a trait, send the full text command",
    ),
    "riven.recommend.the_selected_weapon_does_not_match_this": (
        "指定武器与紫卡家族不匹配",
        "The selected weapon does not match this Riven family",
    ),
    "riven.recommend.attach_a_riven_or_enter_all_of": (
        "请附紫卡图或填写完整实值",
        "Attach a Riven or enter all of its traits",
    ),
    "riven.recommend.specify_the_weapon_variant_detail": (
        "请指定武器变体，可选 {options}",
        "Specify the weapon variant: {options}",
    ),
    "riven.recommend.build_recommendations_with_a_riven_are_unavailable": (
        "该武器或模式暂无带紫卡配卡推荐",
        "Build recommendations with a Riven are unavailable for this weapon or mode",
    ),
    "riven.recommend.check_the_unrecognised_traits": (
        "请核对未识别的词条",
        "Check the unrecognised traits",
    ),
    "riven.recommend.search_incomplete_output_could_not_be_compared": (
        "搜索未跑完，暂不能比较输出",
        "Search incomplete; output could not be compared",
    ),
    "riven.recommend.a_build_matching_this_card_and_mode": (
        "本次没有得到与牌面和模式一致的配装，请重试",
        "A build matching this card and mode was unavailable. Try again.",
    ),
    "riven.recommend.selected_by_reference_dps_variants_in_this": (
        "· 已按参考 DPS 自动选 {name}（同族共 {variant_count} 变体，可指定武器名切换）",
        "· Selected {name} by reference DPS ({variant_count} variants in this family; name a weapon to switch)",
    ),
    "riven.loadout.variant_name_pair": ("{zh_name} | {en_name}", "{en_name} | {zh_name}"),
    "riven.recommend.highest_dps_build_among_tested_variants": (
        "· 已比较 {count} 个变体（{variants}），选出 DPS 最高的一套",
        "· Highest DPS build among {count} tested variants ({variants})",
    ),
    "riven.recommend.candidates_used_different_scenarios_or_attack_forms": (
        "※ 候选有多组工况或攻击形态，仅在图示工况内比较输出。",
        "※ Candidates used different scenarios or attack forms. Scores were compared within the scenario shown.",
    ),
    "riven.recommend.some_candidates_did_not_finish": (
        "※ 部分候选未完成计算。",
        "※ Some candidates did not finish.",
    ),
    "riven.recommend.riven_search_is_unavailable_for_some_candidates": (
        "※ 部分候选暂无带卡覆盖。",
        "※ Riven search is unavailable for some candidates.",
    ),
    "riven.recommend.built_around_your_riven": ("按当前紫卡配装", "Built around your Riven"),
    "riven.analysis.enter_vs_enemy_or_use_benchmark": (
        "写明「对 敌人名」或使用默认标准靶",
        'Enter "vs <enemy>" or use benchmark',
    ),
    "riven.analysis.riven_analysis": ("紫卡分析", "Riven Analysis"),
    "riven.analysis.no_weapon_name_or_stat_values_given": (
        "没有给出武器名和词条数值，也没有附紫卡截图",
        "No weapon name or stat values given, and no riven screenshot attached",
    ),
    "riven.analysis.fill_in_the_usage_and_resend_or": (
        "按用法补全重发；也可直接发「紫卡分析 + 紫卡截图」",
        'Fill in the usage and resend, or send "rivenanalysis" with a riven screenshot',
    ),
    "riven.analysis.rivenanalysis_weapon_stat_value_prefix_a_negative": (
        "紫卡分析 武器名 词条数值…（负词条加「负」前缀）",
        "rivenanalysis <weapon> <stat><value>… (prefix a negative stat with -; write stat names without spaces)",
    ),
    "riven.analysis.example_rivenanalysis": (
        "· 示例\u3000紫卡分析 {example}",
        "· Example\u3000rivenanalysis {example}",
    ),
    "riven.analysis.send_example": ("照示例发", "Send example"),
    "riven.analysis.rivenanalysis": ("紫卡分析 {example}", "rivenanalysis {example}"),
    "riven.analysis.attach_one_riven_screenshot": (
        "请只附一张紫卡图",
        "Attach one Riven screenshot",
    ),
    "riven.analysis.riven_scan": ("紫卡识图", "Riven Scan"),
    "riven.analysis.image_recognition_failed_vision_channel_unavailable_or": (
        "图片识别失败（vision 渠道不可用或未配）",
        "Image recognition failed (vision channel unavailable or not configured)",
    ),
    "riven.analysis.send_it_in_text_form_instead_rivenanalysis": (
        "请按文字格式发送：紫卡分析 武器名 暴伤82.8 范围1.6 负滑暴81.3",
        "Send it in text form instead: rivenanalysis <weapon> CriticalDamage82.8 Range1.6 -Heat45.8",
    ),
    "riven.analysis.unconfirmed": ("未确认", "Unconfirmed"),
    "riven.analysis.local_riven_ocr_please_check_the_result": (
        "本地紫卡 OCR：请核对以下识别结果，尚未用于估价。",
        "Local riven OCR: please check the result below; it has not been used for pricing.",
    ),
    "riven.analysis.weapon": ("武器：{local_weapon}", "Weapon: {local_weapon}"),
    "riven.analysis.after_checking_send_it_as_text_rivenanalysis": (
        "核对后可按文字格式发送「紫卡分析 武器名 词条数值…」。",
        'After checking, send it as text: "rivenanalysis <weapon> <stat><value>…".',
    ),
    "riven.analysis.local_riven_ocr_could_not_finish": (
        "本地紫卡 OCR 未能完成识别",
        "Local riven OCR could not finish",
    ),
    "riven.analysis.check_the_local_environment_models_and_resources": (
        "请检查本地环境、模型与资源后重试",
        "Check the local environment, models and resources, then retry",
    ),
    "riven.analysis.riven_recognition_result_needs_checking_it_has": (
        "紫卡识别结果待核对，尚未用于分析或估价。",
        "Riven recognition result needs checking; it has not been used for analysis or pricing.",
    ),
    "riven.analysis.raw_recognition_structure": ("原始识别结构：", "Raw recognition structure: "),
    "riven.analysis.line_by_line_text": ("逐行原文：", "Line-by-line text:"),
    "riven.analysis.candidates_inferred_by_code_please_confirm": (
        "代码推断候选（需确认）：",
        "Candidates inferred by code (please confirm):",
    ),
    "riven.analysis.check_the_original_image_then_send_loadoutrecommend": (
        "请核对原图后发送「配卡推荐 武器名 模式 词条数值… 等级N 极性=…」。",
        'Check the original image, then send "loadoutrecommend weapon mode traits rank=N polarity=…".',
    ),
    "riven.analysis.please_check_the_original_image_then_send": (
        "请核对原图后按文字格式发送「紫卡分析 武器名 词条数值…」。",
        'Please check the original image, then send it as text: "rivenanalysis <weapon> <stat><value>…".',
    ),
    "riven.analysis.locally_recognized_name_calculated_as_the_only": (
        "本地识别名「{raw_name}」→ 已按「{canonical_name}」计算（唯一数值可行候选）",
        'Locally recognized name "{raw_name}" → calculated as "{canonical_name}" (the only numerically feasible candidate)',
    ),
    "riven.analysis.please_provide_the_weapon_name": (
        "请补武器名。",
        "Please provide the weapon name.",
    ),
    "riven.analysis.check_the_card_title_both_readers_must": (
        "请核对卡面武器名，两个读图结果须指向同一家族。",
        "Check the card title. Both readers must identify the same weapon family.",
    ),
    "riven.analysis.the_two_readers_found_different_official_weapon": (
        "两路读到了不同的官方武器名，请核对卡片标题。",
        "The two readers found different official weapon names; please check the card title.",
    ),
    "riven.analysis.only_the_latin_suffix_was_read_the": (
        "只读到了拉丁词缀，尚未确认卡片武器名。",
        "Only the Latin suffix was read; the card's weapon name is unconfirmed.",
    ),
    "riven.analysis.image_recognition": ("（图片识别）", "(image recognition)"),
    "riven.analysis.image_recognition_line_by_line": (
        "（图片识别·卡面逐行）",
        "(image recognition · line by line)",
    ),
    "riven.analysis.some_stat_names_values_or_text_lines": (
        "有词条名称、数值或原文行未确认，请核对后重发。",
        "Some stat names, values or text lines are unconfirmed; please check and resend.",
    ),
    "riven.analysis.no_confirmable_stats_were_read_please_check": (
        "没有读出可确认的词条，请核对后重发。",
        "No confirmable stats were read; please check and resend.",
    ),
    "riven.analysis.stats_were_read_from_the_image_but": (
        "图片识别到了词条但没读出武器名",
        "Stats were read from the image but the weapon name was not",
    ),
    "riven.analysis.resend_in_text_form_rivenanalysis_weapon": (
        "请补武器名，按文字格式发送：紫卡分析 武器名 {hint}",
        "Resend in text form: rivenanalysis <weapon> {hint}",
    ),
    "riven.analysis.hidden_count": (" + {count} 条未揭示", " + {count} unrevealed"),
    "riven.analysis.invalid_stat_counts": (
        "紫卡词条应为 2~3 条正面 + 0~1 条负面，当前解析到 {positive} 正 {negative} 负{hidden}",
        "A riven has 2-3 positive + 0-1 negative stats; parsed {positive} positive, {negative} negative{hidden}",
    ),
    "riven.analysis.check_the_stat_count_and_resend_prefix": (
        "核对词条条数后重发（负词条加「负」前缀）；截图发错也请重发",
        "Check the stat count and resend (prefix a negative stat with -); resend as well if you sent the wrong screenshot",
    ),
    "riven.analysis.check_hidden_or_duplicate_traits_and_resend": (
        "请核对未揭示或重复的词条，再提交完整卡面。",
        "Check hidden or duplicate traits and resend the complete card.",
    ),
    "riven.analysis.duplicate_stats": (
        "⚠ 同一词条出现两次（{stats}）—— 紫卡不会有重复词条，其中一条很可能是识别错误（常见：元素伤害被读成暴击伤害），请重发一次截图核对",
        "⚠ The same stat appears twice ({stats}) — a riven never has duplicate stats, so one is probably misread (commonly an elemental damage read as Critical Damage); please resend the screenshot to check",
    ),
    "riven.analysis.is_an_inverted_stat_a_sign_more": (
        "「{recoil}」是反转词条：+ 号 = 增加后坐力 = 负面，区间按负面档系数计算（- 号 = 减少后坐力 = 正面）",
        "{recoil} is an inverted stat: a + sign = more recoil = negative, so the range uses the negative-tier factor (a - sign = less recoil = positive)",
    ),
    "riven.analysis.is_an_inverted_stat_a_sign_less": (
        "「{recoil}」是反转词条：- 号 = 减少后坐力 = 正面，区间按正面档系数计算（+ 号 = 增加后坐力 = 负面）",
        "{recoil} is an inverted stat: a - sign = less recoil = positive, so the range uses the positive-tier factor (a + sign = more recoil = negative)",
    ),
    "riven.analysis.riven_scan_detail": ("紫卡识别", "Riven Scan"),
    "riven.analysis.card_category": ("◆ 卡面类别：{category}", "◆ Card category: {category}"),
    "riven.analysis.the_exact_weapon_is_unconfirmed_stats_are": (
        "◆ 具体武器未确认；已保留词条，不进行武器评级、融合或行情查询。",
        "◆ The exact weapon is unconfirmed; stats are kept, with no weapon rating, splicing or price lookup.",
    ),
    "riven.analysis.card_name_calculated_as_values_match_disposition": (
        "卡面识别名「{raw_name}」→ 已按「{weapon}」计算（数值与倾向 {disposition} 吻合）",
        'Card name "{raw_name}" → calculated as "{weapon}" (values match disposition {disposition})',
    ),
    "riven.analysis.riven_weapon_not_found": (
        "未找到紫卡武器「{weapon}」",
        'Riven weapon not found: "{weapon}"',
    ),
    "riven.analysis.weapon_class_unknown_estimated_with_the_rifle": (
        "⚠ 武器类别未知，按步枪基值估算",
        "⚠ Weapon class unknown; estimated with the rifle base value",
    ),
    "riven.analysis.original_inferred_candidate": (
        "{stat}：原值 {original} → 推断候选 {candidate}",
        "{stat}: original {original} → inferred candidate {candidate}",
    ),
    "riven.analysis.the_range_hints_at_a_possible_decimal": (
        "区间提示小数点可能有误，尚无法从图片确认。",
        "The range hints at a possible decimal-point error that the image cannot confirm.",
    ),
    "riven.analysis.only_the_semantic_stat_table_exists_without": (
        "仅有语义词条表，缺少完整逐行原文，尚无法排除整行漏读。",
        "Only the semantic stat table exists, without the full line-by-line text; a missed line cannot be ruled out.",
    ),
    "riven.analysis.the_card_may_have_an_unrecognized_negative": (
        "⚠ 卡面疑似有未被识别的负词条（常见写法「x0.55 {faction}」这类乘数形式），已按 3正1负 的系数计算",
        '⚠ The card may have an unrecognized negative stat (commonly a multiplier form such as "x0.55 {faction}"); calculated with the 3 positive + 1 negative factor',
    ),
    "riven.analysis.card_values_do_not_match_disposition": (
        "卡面数值与倾向 {disp} 不吻合",
        "card values do not match disposition {disp}",
    ),
    "riven.analysis.card_values_do_not_match_disposition_please": (
        "⚠️ 卡面数值与倾向 {disp} 不吻合，请核对武器与词条",
        "⚠️ Card values do not match disposition {disp}; please check the weapon and stats",
    ),
    "riven.analysis.likely_an_old_screenshot_from_before_dispositions": (
        "疑似倾向取消前的旧截图",
        "likely an old screenshot from before dispositions were removed",
    ),
    "riven.analysis.card_values_match_the_old_pre_removal": (
        "⚠️ 卡面数值与取消前的旧倾向吻合（{old_disposition}）—— 疑似倾向取消前的截图，游戏内数值已按 {disp} 缩放，请重新截图后再发",
        "⚠️ Card values match the old pre-removal disposition ({old_disposition}) — likely a screenshot from before the removal; in-game values are now scaled to {disp}, please take a new screenshot and resend",
    ),
    "riven.analysis.the_card_may_have_one_more_unread": (
        "⚠ 卡面疑似还有一条没读出的词条（融合时未选定的「？？？」或漏识别），已按 {positive}正{negative}负 的系数计算",
        '⚠ The card may have one more unread stat (an unselected "???" from splicing, or a missed read); calculated with the {positive} positive + {negative} negative factor',
    ),
    "riven.analysis.calculated_with_your_manual_disposition_de_has": (
        "（已按手输倾向 {disp} 计算；DE 已统一为 {unified}）",
        "(calculated with your manual disposition {disp}; DE has unified it to {unified})",
    ),
    "riven.analysis.the_value_relationships_hint_at_more_unread": (
        "数值关系提示可能还有漏读词条，不能据此确认条数，请核对原图。",
        "The value relationships hint at more unread stats, so the count cannot be confirmed; please check the original image.",
    ),
    "riven.analysis.one_letter_near_match": ("单字近名", "one-letter near match"),
    "riven.analysis.text_contains_the_full_stat_name": (
        "原文含完整词名",
        "text contains the full stat name",
    ),
    "riven.analysis.normalized_trait_name": (
        "{raw_name} → {stat}（{label}）",
        "{raw_name} → {stat} ({label})",
    ),
    "riven.analysis.stat_names_normalized_by_code": (
        "词名按代码归一：",
        "Stat names normalized by code: ",
    ),
    "common.detail_separator": ("；", "; "),
    "riven.analysis.decimal_point_corrected_not_read_from_the": (
        "已修正小数点（截图未读出点号）：",
        "Decimal point corrected (not read from the screenshot): ",
    ),
    "riven.analysis.de_stat_base_value_formula_disposition_unified": (
        "DE 属性基值公式 · 倾向统一 {disposition}",
        "DE stat base-value formula · Disposition unified at {disposition}",
    ),
    "riven.analysis.loadoutrecommend": ("配卡推荐", "loadoutrecommend"),
    "riven.analysis.replay_with_selected_target": (
        "· 所选靶标用于配装复算\u3000",
        "· Replay with selected target\u3000",
    ),
    "riven.analysis.rivenranges": ("词条范围 {query_name}", "rivenranges {query_name}"),
    "riven.analysis.disposition": ("倾向", "Disposition"),
    "riven.analysis.dispo": ("倾向 {query_name}", "dispo {query_name}"),
    "riven.analysis.reference_build": ("参考配卡", "Reference build"),
    "riven.analysis.loadoutrecommend_detail": (
        "配卡推荐 {query_name}",
        "loadoutrecommend {query_name}",
    ),
    "riven.analysis.neg": ("负", "neg "),
    "riven.analysis.same_stat_auctions": ("同词条拍卖", "Same-Stat Auctions"),
    "riven.build.the_standalone_engine_is_offline_or_unreachable": (
        "独立引擎未运行或无法连接",
        "The standalone engine is offline or unreachable",
    ),
    "riven.build.incarnon_melee_note_tier_2_4_evolutions": (
        "※ 灵化近战提示：已计入进化 2–4，进化 1 灵化变身期间的临时加成上游尚未建模，未计入当前数值。",
        "※ Incarnon Melee note: Tier 2–4 evolutions are modeled; temporary Tier 1 Incarnon form bonuses are not yet modeled upstream.",
    ),
    "riven.build.the_standalone_engine_does_not_support_this": (
        "独立引擎暂不支持这把武器",
        "The standalone engine does not support this weapon yet",
    ),
    "riven.build.this_weapon_does_not_support_the_selected": (
        "该武器不支持所选模式。可用模式：{labels}",
        "This weapon does not support the selected mode. Available modes: {labels}",
    ),
    "riven.build.add_to_switch_routes": (
        "※ 可加{modes}切换路线。",
        "※ Add {modes} to switch routes.",
    ),
    "riven.build.showing_incarnon_cycle_by_default_add_to": (
        "※ 默认展示灵化循环，可加{modes}切换。",
        "※ Showing Incarnon cycle by default. Add {modes} to switch modes.",
    ),
    "riven.build.add_to_switch_modes": (
        "※ 可加{modes}切换模式。",
        "※ Add {modes} to switch modes.",
    ),
    "riven.build.single_trait_simulation": (
        "◆ 单词条模拟推荐 · {roll}",
        "◆ Single-trait simulation · {roll}",
    ),
    "riven.build.reference_dps_kpm": (
        "· 参考 DPS {dps} · KPM {kpm}",
        "· Reference DPS {dps} · KPM {kpm}",
    ),
    "riven.build.n_100_weakpoint_n": ("⟦n⟧（100%弱点）⟦/n⟧", " ⟦n⟧(100% weakpoint)⟦/n⟧"),
    "riven.build.v_charge_only_v": ("⟦v⟧仅充能期⟦/v⟧", "⟦v⟧Charge only⟦/v⟧"),
    "riven.build.rollable_bonuses": ("可洗正词条", "Rollable bonuses"),
    "riven.build.fusion_options": ("融合选项", "Fusion options"),
    "riven.build.low_impact_maluses": ("低影响负词条", "Low-impact maluses"),
    "riven.build.charge_ammo_stats": ("· {stats} ", "· {stats}: "),
    "riven.build.the_standalone_engine_reported_a_different_version": (
        "独立引擎回执的版本不符",
        "The standalone engine reported a different version",
    ),
    "riven.build.the_standalone_engine_has_no_trait_model": (
        "独立引擎缺少该武器的词条模型",
        "The standalone engine has no trait model for this weapon",
    ),
    "riven.build.the_request_timed_out_try_again_shortly": (
        "请求超时，请稍后重试。",
        "The request timed out. Try again shortly.",
    ),
    "riven.build.the_standalone_engine_returned_an_invalid_response": (
        "独立引擎响应异常，请重试",
        "The standalone engine returned an invalid response. Try again.",
    ),
    "riven.build.these_traits_could_not_be_calculated": (
        "暂时无法计算这组词条",
        "These traits could not be calculated",
    ),
    "riven.build.the_older_engine_did_not_finish_the": (
        "※ 旧版引擎搜索未完成。",
        "※ The older engine did not finish the search.",
    ),
    "riven.build.enter_the_riven_upgrade_rank_0_8": (
        "请填写紫卡强化等级（0–8）和卡面极性",
        "Enter the Riven upgrade rank (0–8) and polarity",
    ),
    "riven.build.check_the_disposition_when_the_card_was": (
        "请核对截图时的来源倾向",
        "Check the disposition when the card was captured",
    ),
    "riven.build.this_stat_cannot_be_used_in_the": (
        "这个词条暂不能参加计算（{stat}）",
        "This stat cannot be used in the damage estimate ({stat})",
    ),
    "riven.build.check_the_faction_multiplier_and_trait_direction": (
        "请核对派系倍率与词条方向",
        "Check the faction multiplier and trait direction",
    ),
    "riven.build.check_the_trait_values": ("请核对词条数值", "Check the trait values"),
    "riven.build.a_trait_is_repeated": ("同一词条重复填写", "A trait is repeated"),
    "riven.build.the_estimate_did_not_match_this_card": (
        "本次计算没有匹配这张牌面或所选模式，请重试",
        "The estimate did not match this card and mode. Try again.",
    ),
    "riven.build.the_standalone_engine_did_not_confirm_the": (
        "当前独立引擎未确认配卡扩展槽",
        "The standalone engine did not confirm the analysis Exilus slot",
    ),
    "riven.build.the_build_search_used_different_arcanes": (
        "配卡搜索采用的赋能与输入不符",
        "The build search used different Arcanes",
    ),
    "riven.build.the_standalone_engine_did_not_use_the": (
        "独立引擎未按所选战斗条件搜索",
        "The standalone engine did not use the selected combat options",
    ),
    "riven.build.this_portable_engine_only_supports_max_rank": (
        "当前便携引擎只支持满级紫卡。请更新引擎后再搜索非满级配装。",
        "This portable engine only supports max-rank Rivens. Update it to search with a lower-rank card.",
    ),
    "riven.build.traits_fall_outside_the_entered_disposition_range": (
        "词条数值与提交倾向的区间不符。旧卡可按已核实的来源倾向重试，例如「倾向1.3」，也可提供当前卡面。",
        "Traits fall outside the entered disposition range. Provide the confirmed original disposition (e.g. d1.3) or the current card.",
    ),
    "riven.build.universal": ("通用", "Universal"),
    "riven.build.weak_points": ("弱点 {weakpoint_chance}", "Weak points {weakpoint_chance}"),
    "riven.build.body": ("躯干", "body"),
    "riven.build.headshot_triggered": ("（机制需爆头）", " (headshot-triggered)"),
    "riven.build.target_distance": (" · {distance} 米", " · {distance} m"),
    "riven.build.target_duration": (" · {seconds} 秒", " · {seconds} s"),
    "riven.build.uses_the_card_values_shown_original_disposition": (
        "· 按卡面数值计算 · 原卡倾向待核对",
        "· Uses the card values shown · Original disposition unverified",
    ),
    "riven.build.original_disposition_reference": (
        "· 原卡倾向 {source} → 当前参考 {target}",
        "· Original disposition {source} → Reference {target}",
    ),
    "riven.build.incarnon_evolutions": ("◆ 灵化进化", "◆ Incarnon evolutions"),
    "riven.build.the_build_exceeds_capacity": ("装配超过容量", "The build exceeds capacity"),
    "riven.build.overall_riven_comparison_pending": (
        "· 暂未算出整卡收益",
        "· Overall Riven comparison pending",
    ),
    "riven.build.estimated_output_vs_a_no_riven_build": (
        "· 对比无紫卡配装（无{overguard}） · 预计输出 {gain}%",
        "· Estimated output vs a no-Riven build (no {overguard}) {gain}%",
    ),
    "riven.build.no_riven_build_under_the_same_conditions": (
        "· 同工况无紫卡配装 {baseline} DPS · 带卡 {gain}%",
        "· No-Riven build under the same conditions {baseline} DPS · With Riven {gain}%",
    ),
    "riven.build.bundled_no_riven_build_under_the_same": (
        "· 同工况随包无紫卡配装 {baseline} DPS · 带卡 {gain}%",
        "· Bundled no-Riven build under the same conditions {baseline} DPS · With Riven {gain}%",
    ),
    "riven.build.overguard_suffix": ("（含{overguard}）", " (with {overguard})"),
    "riven.build.bundled_reference": ("随包参考", "Bundled reference"),
    "riven.build.standalone_engine": ("独立引擎", "Standalone engine"),
    "riven.build.average_dps_over_s": (
        "· {source} · {secs} 秒平均 DPS {full}{defense}",
        "· {source} · Average DPS over {secs} s {full}{defense}",
    ),
    "riven.build.standalone_engine_dps_unavailable": (
        "· 独立引擎 · 暂缺 DPS",
        "· Standalone engine · DPS unavailable",
    ),
    "riven.build.weapon_stats": ("◆ 武器面板", "◆ Weapon stats"),
    "riven.build.panel_unavailable": ("· 暂缺面板数据", "· Panel unavailable"),
    "riven.build.includes_assumed_arcane_stacks_zero_stack_panel": (
        " · 含预设赋能层数，零层面板未确认",
        " · Includes assumed Arcane stacks, zero-stack panel unconfirmed",
    ),
    "riven.build.provisional_build_calculation_incomplete": (
        "暂定配装 · 计算未完成",
        "Provisional build · Calculation incomplete",
    ),
    "riven.build.recommended_build": ("推荐配装", "Recommended build"),
    "riven.build.no_riven_reference_build": ("无紫卡参考配装", "No-Riven reference build"),
    "riven.build.capacity": ("容量 {used}/{limit}", "Capacity {used}/{limit}"),
    "riven.build.forma": ("极化 {forms} 次", "Forma ×{forms}"),
    "riven.build.slot_mod_rank_drain_polarity_dps_without": (
        "\u3000槽位\u3000MOD\u3000等级\u3000容量\u3000极性\u3000拆下后 DPS\u3000变化",
        "\u3000Slot\u3000MOD\u3000Rank\u3000Drain\u3000Polarity\u3000DPS without\u3000Change",
    ),
    "riven.build.empty": ("空槽", "Empty"),
    "riven.build.your_riven": ("你的紫卡", "Your Riven"),
    "riven.build.riven_polarity": ("紫卡极性", "Riven polarity"),
    "riven.build.at_stacks": ("{name} {stacks} 层", "{name} at {stacks} stacks"),
    "riven.build.stacks_status_chance": ("{status_chance} {chance}", "{status_chance} {chance}"),
    "riven.build.stacks_multishot": (
        "{multishot_name} {multishot}",
        "{multishot_name} {multishot}",
    ),
    "riven.build.gives": ("时，{effects}。", " gives {effects}. "),
    "riven.build.is_the_assumed_arcane_state": (
        "为模拟采用的层数。",
        " is the assumed Arcane state. ",
    ),
    "riven.build.weapon_stats_show_values_before_stacking": (
        "※ {joined}{detail}武器面板显示叠层前数值。",
        "※ {joined}{detail}Weapon stats show values before stacking.",
    ),
    "riven.build.in_the_same_slot_gives_equal_simulated": (
        "※ 同槽换用{serration}，模拟 DPS 相同，少占 {saving} 点容量。",
        "※ {serration} in the same slot gives equal simulated DPS and saves {saving} capacity.",
    ),
    "riven.build.each_row_compares_dps_with_that_slot": (
        "※ 拆下这一张后的 DPS 与上方整套对比。其他 MOD、辅助装备和进化照原配装。",
        "※ Each row compares DPS with that slot empty against the full build shown above.",
    ),
    "riven.build.means_the_impact_is_unavailable": (
        "※ — 表示这张卡暂时算不出影响",
        "※ — means the impact is unavailable",
    ),
    "riven.build.empty_detail": ("未装备", "Empty"),
    "riven.build.unconfirmed": ("待确认", "Unconfirmed"),
    "riven.build.full_set_bonus_at_rank_0_saves": (
        "；套装特效 0 级满收益、省极化",
        "; full set bonus at rank 0, saves Forma",
    ),
    "riven.build.rank_drain": (
        "{name}（{rank}级，容量 {drain}{set_bonus}）",
        "{name} (rank {rank}, drain {drain}{set_bonus})",
    ),
    "riven.build.rank": ("{name}（{rank}级）", "{name} (rank {rank})"),
    "riven.build.additional_equipment": ("◆ 辅助装备", "◆ Additional equipment"),
    "riven.build.exilus": ("· 扩展槽\u3000{utility}", "· Exilus\u3000{utility}"),
    "riven.build.arcane": ("· 赋能\u3000{arcanes}", "· Arcane\u3000{arcanes}"),
    "riven.build.capacity_detail": ("（容量 +{gain}）", " (capacity +{gain})"),
    "riven.build.stance": ("· 架势\u3000{name}", "· Stance\u3000{name}"),
    "riven.build.engine_options_conflict_with_the_request": (
        "引擎可选参数与既定工况不符",
        "Engine options conflict with the request",
    ),
    "riven.build.malus_direction": ("负", "−"),
    "riven.build.bonus_direction": ("正", "+"),
    "riven.build.same_scenario_comparison": ("◆ 同工况输出对照", "◆ Same-scenario comparison"),
    "riven.build.no_riven_current_riven_reference_riven_dps": (
        "· 无紫卡 {base} / 当前紫卡 {actual} / 参考紫卡 {candidate} DPS",
        "· No Riven {base} / Current Riven {actual} / Reference Riven {candidate} DPS",
    ),
    "riven.build.candidate_traits_modeled_max_rolls": (
        "· 候选词条（模拟满值） ",
        "· Candidate traits (modeled max rolls) ",
    ),
    "riven.build.reroll_priorities": ("◆ 洗卡优先看", "◆ Reroll priorities"),
    "riven.build.low_impact_maluses_detail": (
        "· 低影响负面\u3000{names}",
        "· Low-impact maluses\u3000{names}",
    ),
    "riven.build.high_risk_maluses": (
        "· 高风险负面\u3000{names}",
        "· High-risk maluses\u3000{names}",
    ),
    "riven.build.high_risk_malus_reduced_by_more_than": (
        "· 高风险负面\u3000{name}减幅超过 ⟦m⟧{threshold}%⟦/m⟧",
        "· High-risk malus\u3000{name} reduced by more than ⟦m⟧{threshold}%⟦/m⟧",
    ),
    "riven.build.suggested_gains_use_builds_reoptimized_for_each": (
        "※ 建议收益按词条重配后试算。",
        "※ Suggested gains use builds reoptimized for each trait.",
    ),
    "riven.build.v_charge_only_v_detail": (
        "· {stats} ⟦v⟧仅充能期⟦/v⟧",
        "· {stats} ⟦v⟧Charge only⟦/v⟧",
    ),
    "riven.analysis.within_variation": ("差异不明显", "Within variation"),
    "riven.ranges.positive": ("正面", "Positive"),
    "riven.ranges.spliced_stats_positive": ("融合词条·正面", "Spliced Stats · Positive"),
    "riven.ranges.negative": ("负面", "Negative"),
    "riven.ranges.other_combos_rivenranges": (
        "※ 其余组合：词条范围 {weapon} ",
        "※ Other combos: rivenranges {weapon} ",
    ),
    "riven.ranges.group_single": ("◆ {label}（{count} 条）", "◆ {label} ({count} stat)"),
    "riven.ranges.group_multiple": ("◆ {label}（{count} 条）", "◆ {label} ({count} stats)"),
    "riven.ranges.reason_no_stats_can_be_listed_for": (
        "◆ 原因：该武器在这个组合下列不出词条（职业池为空？）",
        "◆ Reason: no stats can be listed for this weapon under this combo (empty class pool?)",
    ),
    "riven.ranges.filtered_to_the_stat_s_you_named": (
        "※ 已按你点名的 {count} 条词条过滤",
        "※ Filtered to the {count} stat(s) you named",
    ),
    "riven.ranges.this_weapon_cannot_roll_these_stats_omitted": (
        "※ ⚠ 这些词条该武器刷不出，已略去：{stats}",
        "※ ⚠ This weapon cannot roll these stats, omitted: {stats}",
    ),
    "riven.ranges.a_riven_can_have_at_most_1": (
        "※ 融合词条同一张卡最多 1 项（Update 44 {splicer}）",
        "※ A riven can have at most 1 spliced stat (Update 44 {splicer})",
    ),
    "riven.ranges.physical_damage_stats_marked_have_limited_evidence": (
        "※ 带 ? 的物理伤害词条资格待确认，当前证据不足。",
        "※ Physical damage stats marked ? have limited evidence and remain unconfirmed.",
    ),
    "riven.ranges.unknown_survey_time": ("时间未知", "time unknown"),
    "riven.ranges.stats_marked_not_seen_in_the_warframe": (
        "※ 带 ? 的 {stats}：warframe.market 挂单抽样（{survey_time}，{sample_count} 条）里没见过，可能只是样本里没有或样本早于热修，按「未确认」照列",
        '※ Stats marked ? ({stats}): not seen in the warframe.market listing sample ({survey_time}, {sample_count} listings); the sample may simply lack them or predate a hotfix; listed as "unconfirmed"',
    ),
    "riven.ranges.columns": ("※ 列：", "※ Columns: "),
    "riven.ranges.max_rank_card_unified_disposition_random_factor": (
        "（满级卡面，统一倾向 {disp}，随机系数 ±10%）",
        " (max-rank card, unified disposition {disp}, random factor ±10%)",
    ),
    "riven.ranges.riven_stat_ranges_detail": (
        "{weapon} 紫卡词条范围（{combo}）",
        "{weapon} Riven Stat Ranges ({combo})",
    ),
    "riven.analysis.weapon_mechanics": ("武器机制：", "Weapon mechanics: "),
    "riven.analysis.ranges_use_the_card_multipliers_raw_readings": (
        "；区间按卡面倍率计算，原读数保留",
        "; ranges use the card multipliers, raw readings kept",
    ),
    "riven.analysis.weapon_disposition": (
        "◆ 武器：{name}｜倾向 {disposition}（{dots}）",
        "◆ Weapon: {name}｜Disposition {disposition} ({dots})",
    ),
    "riven.analysis.verdict": ("◆ 判定：{verdict}", "◆ Verdict: {verdict}"),
    "riven.analysis.stat_range_vs_mid_position": (
        "\u3000词条\u3000区间\u3000距中\u3000区间位",
        "\u3000Stat\u3000Range\u3000Vs Mid\u3000Position",
    ),
    "riven.analysis.card_shows_positive": ("（卡面-号·正面）", " (card shows -; positive)"),
    "riven.analysis.no_official_base_value_not_on_the": (
        "· {stat_value}\u3000该词条无官方基值（wiki 未收录），无法算区间",
        "· {stat_value}\u3000No official base value (not on the wiki); range unavailable",
    ),
    "riven.analysis.card_shows_negative": ("（卡面+号·负面）", " (card shows +; negative)"),
    "riven.analysis.unrevealed_analyzed_after_splicing": (
        "· ？？？\u3000未揭示（融合选定后再分析）\u3000—\u3000—",
        "· ???\u3000Unrevealed (analyzed after splicing)\u3000—\u3000—",
    ),
    "riven.analysis.stats_have_unknown_polarity_and_only_count": (
        "※ 「？？？」词条正负未知，只计入词条数：词条数决定系数，已知词条的区间照常给出",
        '※ "???" stats have unknown polarity and only count toward the stat total: the count sets the multiplier; ranges for known stats are unchanged',
    ),
    "riven.analysis.positive_vs_mid_high_roll_for_negative": (
        "※ 距中为正 = 高卷；负词条按幅度算距中和幅度位，幅度越大越友好；区间 = DE 基值 × 倾向 × 词条数系数 × 0.9~1.1",
        "※ Positive Vs Mid = high roll; for negative stats both columns measure magnitude; Range = DE base × disposition × stat-count factor × 0.9~1.1",
    ),
    "riven.splice.uses": ("\u3000消耗 ", "\u3000Uses "),
    "riven.splice.either_polarity": ("正负皆可", "either polarity"),
    "riven.splice.needs_negative": ("需负面", "needs negative"),
    "riven.splice.needs_positive": ("需正面", "needs positive"),
    "riven.splice.missing": ("缺{lack}（{direction}）", "Missing {lack} ({direction})"),
    "riven.splice.or": ("或", " or "),
    "riven.splice.from_amount": ("{amount}起", "from {amount}"),
    "riven.splice.approximate_prefix": ("约", "~"),
    "riven.splice.already_spliced_named": (
        "◆ 融合建议：已有融合词条（{names}），不能再融合",
        "◆ Splice Suggestions: already has a spliced stat ({names}); cannot splice again",
    ),
    "riven.splice.already_spliced": (
        "◆ 融合建议：已有融合词条，不能再融合",
        "◆ Splice Suggestions: already has a spliced stat; cannot splice again",
    ),
    "riven.splice.insufficient_conditions": ("条件不足", "insufficient conditions"),
    "riven.splice.splice_suggestions_not_assessed": (
        "◆ 融合建议：暂不判断（{why}）",
        "◆ Splice Suggestions: not assessed ({why})",
    ),
    "riven.splice.splice_suggestions_current_stats_form_no_recipe": (
        "◆ 融合建议：现有词条凑不成任何配方",
        "◆ Splice Suggestions: current stats form no recipe",
    ),
    "riven.splice.splice_suggestions_projected": (
        "◆ 融合建议（预计）",
        "◆ Splice Suggestions (projected)",
    ),
    "riven.splice.splice_suggestions_projected_total": (
        "◆ 融合建议（预计，共 {count} 条）",
        "◆ Splice Suggestions (projected, {count} total)",
    ),
    "riven.splice.header": (
        "\u3000融合词条\u3000理论区间\u3000距中\u3000区间位",
        "\u3000Spliced Stat\u3000Range\u3000Vs Mid\u3000Position",
    ),
    "riven.splice.more_splice_suggestions_on_the_next_page": (
        "※ 融合建议其余 {remaining} 条见续页",
        "※ {remaining} more splice suggestions on the next page",
    ),
    "riven.splice.note": (
        "※ 融合建议按英文 wiki 公式预计：继承被消耗两条中较高的随机值；「起」= 保留现有词条、洗出缺项后再融合",
        '※ Splice suggestions are projected with the English wiki formula: the result inherits the higher random value of the two consumed stats; "from" = keep the current stat, reroll the missing one, then splice',
    ),
    "riven.splice.weapon": ("◆ 武器：{name}", "◆ Weapon: {name}"),
    "riven.splice.splice_suggestions_projected_of": (
        "◆ 融合建议（预计，第 {start}–{total} 条，共 {total} 条）",
        "◆ Splice Suggestions (projected, {start}–{total} of {total})",
    ),
    "riven.splice.riven_analysis_splice_suggestions_cont": (
        "紫卡分析 · 融合建议续",
        "Riven Analysis · Splice Suggestions (cont.)",
    ),
    "riven.analysis.same_stat_listings_warframe_market_is_unreachable": (
        "◆ 同词条挂单：warframe.market 暂时查不到，稍后重试",
        "◆ Same-Stat Listings: warframe.market is unreachable right now, try again later",
    ),
    "riven.analysis.matched_stats": ("· 匹配词条：{cond}", "· Matched stats: {cond}"),
    "riven.analysis.same_stat_listings_buyout": (
        "◆ 同词条挂单（一口价）",
        "◆ Same-Stat Listings (buyout)",
    ),
    "riven.analysis.matched_stats_lowest_lowest_online_median": (
        "\u3000匹配词条\u3000最低\u3000在线最低\u3000中位",
        "\u3000Matched Stats\u3000Lowest\u3000Lowest Online\u3000Median",
    ),
    "riven.analysis.listings": ("（{n} 条）", " ({n} listings)"),
    "riven.analysis.no_exact_same_stat_samples_found_this": (
        "· {cond}\u3000本次未找到完全同词条样本\u3000—\u3000—",
        "· {cond}\u3000No exact same-stat samples found this time\u3000—\u3000—",
    ),
    "riven.analysis.same_stat_listings_positive_negative_stat_names": (
        "※ 同词条挂单：正负词条名称与条数全同（不比数值、洗数）；warframe.market 一口价，非成交价；中位取低价样本（最多 20 条）",
        "※ Same-stat listings: positive/negative stat names and counts match exactly (values and rerolls not compared); warframe.market buyout prices, not trade prices; the median uses the low-price samples (up to 20)",
    ),
    "riven.splice.universal_all_weapons": ("通用 · 所有武器", "Universal · All Weapons"),
    "riven.splice.guns": ("枪械 · {classes}", "Guns · {classes}"),
    "riven.splice.applies_to": ("◆ 适用：{scope}", "◆ Applies to: {scope}"),
    "riven.splice.recipe_group_count": ("◆ {label}（{count} 个）", "◆ {label} ({count})"),
    "riven.splice.spliced_stat_stat_1_stat_2": (
        "\u3000融合词条\u3000原词条一\u3000原词条二",
        "\u3000Spliced Stat\u3000Stat 1\u3000Stat 2",
    ),
    "riven.splice.no_recipe_stat": (
        "◆ 原因：没有符合条件的融合配方（{stat}）",
        "◆ Reason: no matching splice recipes ({stat})",
    ),
    "riven.splice.no_recipe": (
        "◆ 原因：没有符合条件的融合配方",
        "◆ Reason: no matching splice recipes",
    ),
    "riven.splice.weapons_cannot_splice_it": (
        "※ {stat}：{archgun}武器不可融合",
        "※ {stat}: {archgun} weapons cannot splice it",
    ),
    "riven.splice.both_source_stats_are_consumed_the_spliced": (
        "※ 两条原词条被消耗；融合词条总是正面，若消耗的原词条里有负面，补上的随机词条也是负面",
        "※ Both source stats are consumed; the spliced stat is always positive, and if a consumed stat was negative, the random stat added in its place is negative too",
    ),
    "riven.splice.the_spliced_stat_inherits_the_higher_random": (
        "※ 融合词条继承两条原词条中较高的随机值；一张卡只能有 1 条融合词条，锁定、不随洗卡变",
        "※ The spliced stat inherits the higher random value of the two sources; a card can have only 1 spliced stat, and it is locked and does not change on reroll",
    ),
    "riven.splice.source_english_wiki_riven_mods_splicing": (
        "※ 来源：英文 wiki「Riven Mods · Splicing」（{splicer}）",
        '※ Source: English wiki "Riven Mods · Splicing" ({splicer})',
    ),
    "riven.splice.recipe_title_stat": ("紫卡融合配方：{stat}", "Riven Splicing Recipes: {stat}"),
    "riven.splice.recipe_title": ("紫卡融合配方", "Riven Splicing Recipes"),
    "riven.traits.incarnon_cycle_weakpoint_charge": (
        "灵化循环（攒条全弱点）",
        "Incarnon Cycle (weakpoint charge)",
    ),
    "riven.traits.incarnon_n_a": ("灵化无效", "Incarnon N/A"),
    "riven.traits.handling": ("看手感", "Handling"),
    "riven.traits.ballistics": ("看弹道/衰减", "Ballistics"),
    "riven.traits.low_ammo": ("影响续航", "Low ammo"),
    "riven.traits.charge_only": ("仅充能期", "Charge only"),
    "riven.traits.reserve": ("看续航", "Reserve"),
    "riven.traits.see_modes": ("见各模式", "See modes"),
    "riven.traits.unconfirmed": ("资格待确认", "Unconfirmed"),
    "riven.traits.faction": ("按派系", "Faction"),
    "riven.traits.recalculation_pending": ("待复算", "Recalculation pending"),
    "riven.traits.unmodeled": ("未模拟", "Unmodeled"),
    "riven.traits.weakpoint": ("弱点命中", "Weakpoint"),
    "riven.traits.build_specific": ("看组合", "Build-specific"),
    "riven.traits.high_risk": ("高风险", "High risk"),
    "riven.traits.low_impact": ("低影响", "Low impact"),
    "riven.traits.trade_off": ("需权衡", "Trade-off"),
    "riven.traits.trait": ("词条", "Trait"),
    "riven.traits.median_roll": ("牌面中位值", "Median roll"),
    "riven.traits.change": ("{metric} 变化", "{metric} change"),
    "riven.traits.notes": ("备注", "Notes"),
    "riven.traits.median_max_rank_rolls_named_element_tags": (
        "※ 按满级 {roll} 中位值试算；「XX套」为对应元素配装同套对照。",
        "※ Median max-rank {roll} rolls; named element tags use a matching no-Riven build.",
    ),
    "riven.traits.add_2_1_or_shield": ("可加「2+1-」「护盾」，", ' Add "2+1-" or "shield".'),
    "riven.traits.the_default_is_3_1": ("默认看 3+1−，", " The default is 3+1−."),
    "riven.traits.omit_overguard_for_the_default_target": (
        "去「超宏」看默认。",
        ' Omit "overguard" for the default target.',
    ),
    "riven.traits.add_2_1_or_overguard": ("可加「2+1-」「超宏」，", ' Add "2+1-" or "overguard".'),
    "riven.traits.omit_shield_for_the_default_target": (
        "去「护盾」看默认。",
        ' Omit "shield" for the default target.',
    ),
    "riven.traits.add_2_1_overguard_or_shield": (
        "可加「2+1-」「超宏」「护盾」。",
        ' Add "2+1-", "overguard", or "shield".',
    ),
    "riven.traits.the_default_is_3_1_add_overguard": (
        "默认看 3+1−，可加「超宏」「护盾」。",
        ' The default is 3+1−. Add "overguard" or "shield".',
    ),
    "riven.traits.live_reference_builds_all_traits": (
        "◆ 实时参考配装 · 全词条",
        "◆ Live reference builds · All traits",
    ),
    "riven.traits.bundled_reference_builds_all_traits": (
        "◆ 随包参考配装 · 全词条",
        "◆ Bundled reference builds · All traits",
    ),
    "riven.traits.weakpoint_scope_only_use_100_weakpoint_hits": (
        "※ 弱点边界：仅「{weakpoint_damage}/{weakpoint_critical}」按同套配装 100% 弱点命中单独试算，代表满弱点上限，不与躯干词条直比；不含弱点专属换卡/赋能，无弱点攻击（如范围爆炸）不生效。",
        "※ Weakpoint scope: only {weakpoint_damage}/{weakpoint_critical} use 100% weakpoint hits on the same build (upper bound; not directly comparable to body-hit traits); excludes weakpoint mod/arcane swaps, and hits without weakpoints (e.g., AoE blasts) gain 0%.",
    ),
    "riven.traits.kpm_means_kills_per_minute": (
        "※ KPM 为每分钟击杀数。",
        "※ KPM means kills per minute.",
    ),
    "riven.traits.all_traits": ("◆ 全词条对照", "◆ All traits"),
    "riven.traits.fixed_build_with_median_max_rank_3": (
        "※ 固定配装，按满级三正一负中位值试算。",
        "※ Fixed build with median max-rank 3+/1− rolls.",
    ),
    "riven.traits.bonuses": ("正词条", "Bonuses"),
    "riven.traits.maluses": ("负词条", "Maluses"),
    "riven.traits.fusion_traits": ("融合词条", "Fusion traits"),
    "riven.traits.roll_eligibility_unconfirmed": ("可洗资格待确认", "Roll eligibility unconfirmed"),
    "riven.traits.enter_2_or_3_bonuses_and_at": (
        "请填完整的 2 或 3 条正面和至多 1 条负面",
        "Enter 2 or 3 bonuses and at most 1 malus",
    ),
    "riven.sale.use_a_valid_http_s_csv_json": (
        "请填写有效的 HTTP(S) CSV/JSON 快照网址",
        "Use a valid HTTP(S) CSV/JSON snapshot URL",
    ),
    "riven.sale.selling_reference": ("◆ 出售参考", "◆ Selling reference"),
    "riven.sale.configure_a_valid_selling_reference_url": (
        "请在后台填写有效的出售参考网址",
        "Configure a valid selling reference URL",
    ),
    "riven.sale.selling_reference_is_temporarily_unavailable": (
        "出售参考源暂时无法读取",
        "Selling reference is temporarily unavailable",
    ),
    "riven.sale.weapon_not_listed_by_the_selling_reference": (
        "出售参考表未列出该武器",
        "Weapon not listed by the selling reference",
    ),
    "riven.sale.not_listed": ("未列", "Not listed"),
    "riven.sale.positive_traits": ("正词条", "Positive traits"),
    "riven.sale.negative_traits": ("负词条", "Negative traits"),
    "riven.sale.showing_the_last_available_reference": (
        "· 暂用上次读取的资料",
        "· Showing the last available reference",
    ),
    "tents.task.fast": ("{task}（快速）", "{task} (fast)"),
    "riven.render.trend": ("走势", "Trend"),
    "riven.render.stat": ("词条", "Stat"),
    "riven.render.no_valid_data_in_range": ("（区间内无有效数据）", "(no valid data in range)"),
    "riven.render.chart_time_label": ("（{s}）", " ({s})"),
    "riven.ocr.provider_unavailable": (
        "紫卡主读渠道不可用。",
        "The primary Riven OCR provider is unavailable.",
    ),
    "riven.ocr.read_failed": (
        "紫卡 OCR 请求或图像处理失败，请稍后再试。",
        "The Riven OCR request or image processing failed. Please try again.",
    ),
    "riven.ocr.multiple_cards": (
        "画面中有多个完整紫卡，请仅保留要分析的一张卡。",
        "Multiple complete Riven cards were detected. Crop the image to the card you want to analyze.",
    ),
    "riven.ocr.unconfirmed": (
        "紫卡识别结果待核对。多次读取未能确认同一组完整词条，请裁出单张卡或按文字格式发送。",
        "Repeated scans could not confirm the same complete set of Riven stats. Crop to a single card or send the stats as text.",
    ),
    "riven.mode.base": ("常态", "Base"),
    "riven.mode.melee_base": ("平砍", "Base"),
    "riven.mode.alternate": ("副射", "Alternate fire"),
    "riven.mode.heavy": ("重击", "Heavy attack"),
    "riven.mode.slam": ("重击震地", "Heavy slam"),
    "riven.mode.cycle": ("灵化循环", "Incarnon cycle"),
    "riven.mode.incarnon": ("灵化形态", "Incarnon form"),
    "riven.ranges.combo_two_positive": ("2正", "2 Pos"),
    "riven.ranges.combo_two_positive_negative": ("2正1负", "2 Pos 1 Neg"),
    "riven.ranges.combo_three_positive": ("3正", "3 Pos"),
    "riven.ranges.combo_three_positive_negative": ("3正1负", "3 Pos 1 Neg"),
    "riven.traits.metres": (" 米", " m"),
    "riven.traits.seconds": (" 秒", " s"),
    "riven.ocr.rank_traits_conflict": (
        "词条数值与可行的强化等级不一致。请核对底部亮点、容量和词条数值，旧卡可补已知来源倾向。",
        "The trait values disagree with the possible ranks. Check the lit pips, drain and traits, or supply the known original disposition.",
    ),
    "riven.mode.incarnon_cycle": ("{incarnon}循环", "{incarnon} cycle"),
    "riven.mode.index": ("模式 {index}", "Mode {index}"),
    "riven.traits.element_build": ("{element}套", "{element}"),
    "riven.analysis.stats_positive": ("◆ 词条（{positive} 正", "◆ Stats ({positive} pos"),
    "riven.analysis.stats_negative": (" {negative} 负", " {negative} neg"),
    "riven.analysis.stats_hidden": ("，{hidden} 条未揭示）", ", {hidden} unrevealed)"),
    "riven.ocr.rank_pips_conflict": (
        "读图等级 {rank} 与底部亮点数 {pips} 矛盾。请核对后手填等级。",
        "Read rank {rank} disagrees with {pips} lit pips. Check and enter the rank.",
    ),
    "riven.ocr.rank_drain_conflict": (
        "容量 {drain} 与已读强化点或槽位颜色不一致。请核对右上角容量{mastery}，或手填等级。",
        "Drain {drain} disagrees with the lit pips or slot color. Check the top-right drain{mastery}, or enter the rank.",
    ),
    "riven.ocr.mastery_rank": ("、段位 {rank}", " and Mastery Rank {rank}"),
    "riven.ocr.rank_ambiguous": (
        "可行强化等级为 {options}。请补卡底亮点数或手填等级，也可核对容量颜色和旧卡来源倾向。",
        "Possible upgrade ranks are {options}. Enter the rank or show the lit pips, slot drain color or known original disposition.",
    ),
    "riven.source.unconfirmed_name": (
        "词条名认不出：{line}",
        "Could not recognize the trait name: {line}",
    ),
    "riven.source.invalid_precision": (
        "数值精度无法保留：{line}",
        "Could not preserve numeric precision: {line}",
    ),
    "riven.source.invalid_multiplier": (
        "乘数读不出：{line}",
        "Could not read the multiplier: {line}",
    ),
    "riven.source.missing_polarity": ("无极性符号：{line}", "Missing polarity sign: {line}"),
    "riven.source.unparsed_trait": ("疑似词条未解析：{line}", "Possible unparsed trait: {line}"),
    "riven.source.missing_value": ("无数值：{line}", "Missing value: {line}"),
    "riven.source.invalid_value": ("数值读不出：{line}", "Could not read the value: {line}"),
    "riven.splice.reason_hidden_stats": ("有未揭示的「？？？」词条", 'has unrevealed "???" stats'),
    "riven.splice.reason_incomplete_stats": (
        "词条没读全或两路识别不一致",
        "stats not fully read or the two readers disagree",
    ),
    "riven.splice.reason_legacy_values": (
        "疑似倾向调整前的旧截图",
        "looks like a screenshot from before the disposition change",
    ),
    "riven.splice.reason_non_current_disposition": (
        "手输倾向不是当前倾向",
        "the typed disposition is not the current one",
    ),
    "riven.splice.reason_unknown_weapon_class": ("武器类别未确定", "weapon class not determined"),
    "riven.splice.reason_unverified_values": (
        "数值与当前区间对不上",
        "values do not match the current ranges",
    ),
    "riven.splice.reason_unverified_weapon_traits": (
        "这把武器的词条可用性未确认",
        "stat availability for this weapon is unconfirmed",
    ),
    "riven.splice.reason_duplicate_stat": ("有重复词条", "has duplicate stats"),
    "riven.splice.reason_unknown_stat": ("有认不出的词条", "has unrecognized stats"),
    "riven.splice.reason_out_of_range": ("数值超出区间", "value out of range"),
    "riven.splice.reason_invalid_value": ("数值不合法", "invalid value"),
    "riven.splice.reason_stat_not_allowed": (
        "词条与武器类别或正负不符",
        "stat does not fit the weapon class or polarity",
    ),
    "riven.splice.reason_counts_mismatch": (
        "词条数与正负布局不符",
        "stat count does not fit the positive/negative layout",
    ),
    "riven.splice.reason_invalid_counts": ("正负条数不合法", "invalid positive/negative counts"),
    "riven.splice.reason_pool_unavailable": ("缺少词条池数据", "stat pool data missing"),
    "riven.splice.reason_missing_base": ("缺少词条基值", "stat base value missing"),
    "riven.splice.reason_unsupported_class": (
        "该武器类别暂不支持",
        "this weapon class is not supported yet",
    ),
    "riven.splice.reason_no_matching_recipe": (
        "现有词条凑不成任何配方",
        "current stats form no recipe",
    ),
    "riven.splice.reason_invalid_stats": ("词条结构不合法", "invalid stat structure"),
    "riven.splice.reason_invalid_disposition": ("倾向参数不合法", "invalid disposition parameter"),
    "render.riven_ranges": ("RIVEN RANGES", "RIVEN RANGES"),
    "render.riven_splice": ("RIVEN SPLICING", "RIVEN SPLICING"),
    "render.riven_analysis": ("RIVEN ANALYSIS", "RIVEN ANALYSIS"),
    "render.riven_disposition": ("RIVEN DISPOSITION", "RIVEN DISPOSITION"),
    "render.riven_traits": ("RIVEN TRAITS", "RIVEN TRAITS"),
    "render.riven_build": ("BUILD RECOMMENDATIONS", "BUILD RECOMMENDATIONS"),
    "riven.build.effect_unavailable": ("暂无效果说明", "Effect description unavailable"),
    "riven.build.panel_physical": ("物理", "Physical"),
    "riven.build.panel_elemental": ("元素", "Elemental"),
    "riven.build.panel_special": ("特殊", "Special"),
    "riven.build.other_damage": ("其他伤害", "Other damage"),
    "riven.recommend.queue_unavailable": (
        "计算队列暂不可用，请稍后重试。",
        "The calculation queue is unavailable. Try again shortly.",
    ),
    "riven.recommend.execution_failed": (
        "配卡计算未完成，请稍后重试。",
        "Build calculation did not finish. Try again shortly.",
    ),
    "riven.sale.unknown_trait": ("未确认", "Unconfirmed"),
    "riven.build.without_layer": ("无{layer}", "No {layer}"),
    "riven.build.with_layer": ("带{layer}", "{layer} enabled"),
    "riven.build.simulated_shield": (
        "模拟{shield}（基准 {base}）",
        "Simulated {shield} ({base} base)",
    ),
    "riven.build.native_shield": ("原生{shield}", "Native {shield}"),
    "riven.build.target_scenario": (
        "◆ {mode} · {difficulty} {enemy} Lv{level} · {hit}{defense}",
        "◆ {mode} · {difficulty} {enemy} Lv{level} · {hit}{defense}",
    ),
    "riven.build.panel_radial": ("范围{damage}（单次命中）", "Explosion {damage} per hit"),
    "riven.build.panel_damage": (
        "· {damage_label} {damage} · {crit_label} {crit} · {multiplier_label} ×{multiplier}",
        "· {damage_label} {damage} · {crit_label} {crit} · {multiplier_label} ×{multiplier}",
    ),
    "riven.build.panel_rate": (
        "· {status_label} {status} · {rate_label} {rate}/秒",
        "· {status_label} {status} · {rate_label} {rate}/s",
    ),
    "riven.build.panel_multishot": (" · {label} {amount}", " · {label} {amount}"),
    "riven.build.exilus_label": ("扩展槽", "Exilus"),
    "riven.build.stance_label": ("架势", "Stance"),
    "riven.build.arcane_label": ("赋能", "Arcane"),
    "riven.build.aiming": ("瞄准", "Aiming"),
    "riven.build.spread_on": ("散布开启", "Spread on"),
    "riven.build.spread_off": ("散布关闭", "Spread off"),
    "riven.recommend.weakpoint_input": ("请核对弱点命中率", "Check the weak-point hit chance"),
    "riven.build.combo": ("连击 ×{multiplier}", "Combo ×{multiplier}"),
    "riven.build.combat_distance": ("距离 {distance} 米", "Distance {distance} m"),
    "riven.build.nearest_enemy_distance": ("最近敌人 {distance} 米", "Nearest enemy {distance} m"),
    "riven.build.armour_strip": ("剥甲 {fraction}", "Armor strip {fraction}"),
    "riven.build.elemental_armour_strip": (
        "元素剥甲 {fraction}",
        "Elemental armor strip {fraction}",
    ),
    "riven.ocr.image_format": (
        "⚠️ 图片格式无效，请换成 PNG 或 JPEG 后重发",
        "⚠️ Invalid image. Resend as PNG or JPEG.",
    ),
    "riven.ocr.image_bytes": (
        "⚠️ 图片体积过大，请压缩或缩图后重发",
        "⚠️ Image file too large. Compress or resize it and resend.",
    ),
    "riven.ocr.image_pixels": (
        "⚠️ 图片像素或长边超限，请缩图后重发",
        "⚠️ Image dimensions exceed the limit. Resize and resend.",
    ),
    "damage.apply_alt_form.charge_dps_includes_charge_time": (
        "，蓄力 {charge_seconds}s，DPS 已计蓄力时间",
        ", charge {charge_seconds}s, DPS includes charge time",
    ),
    "damage.apply_alt_form.form_base": (
        "形态：{label}（{value_2} 基础 {ftot}",
        "Form: {label} ({value_2} base {ftot}",
    ),
    "damage.apply_alt_form.is_weapon_default_main_segment_calculated": (
        "「{label}」即该武器的默认主段，按默认形态计算",
        '"{label}" is this weapon\'s default main segment, calculated as the default form',
    ),
    "damage.apply_alt_form.no_form_data_weapon_covered_by": (
        "该武器没有「{label}」形态数据（wiki 未收录），仍按默认形态计算",
        'No "{label}" form data for this weapon (not covered by the wiki); calculated as the default form',
    ),
    "damage.apply_alt_form.perfect_shot": ("完美射击", "Perfect Shot"),
    "damage.apply_alt_form.perfect_shot_release_at_exact_moment": (
        "该武器的蓄力数据只收录了「完美射击」（掐准时机松手），普通满蓄力未收录，以下按完美射击计算",
        'Only the "Perfect Shot" (release at the exact moment) is on record for this weapon\'s charge data, a normal full charge is not recorded; calculated as a Perfect Shot below',
    ),
    "damage.apply_alt_form.radial_cluster_segments_use_form": (
        "；范围/集束段换成该形态的",
        "; radial / cluster segments use this form's",
    ),
    "damage.apply_alt_form.shot_burst": ("，点射 {count} 发/次", ", {count}-shot burst"),
    "damage.apply_deployment.archwing_radial_damage": ("空战范围伤害", "Archwing Radial Damage"),
    "damage.apply_deployment.deployment_archwing_panel": (
        "部署：空战（Archwing）面板",
        "Deployment: Archwing panel",
    ),
    "damage.apply_deployment.deployment_ground_atmosphere_gravimag_default_panel": (
        "部署：地面/大气（Gravimag 默认面板）（可用「空战」切到空战面板）",
        'Deployment: ground / atmosphere (Gravimag default panel) (use "aerial" to switch to the Archwing panel)',
    ),
    "damage.apply_deployment.magazine_uses_archwing_value": (
        "；弹匣按空战值",
        "; magazine uses the Archwing value",
    ),
    "damage.apply_deployment.plus_an_archwing_radial_damage_segment": (
        "；另有空战范围伤害段",
        "; plus an Archwing radial damage segment",
    ),
    "damage.apply_incarnon_form.attack_range_is_informational_hit_counts": (
        "攻击范围 +{value_1} 米仅作说明，不模拟命中数量",
        "Attack range +{value_1} m is informational only; hit counts are not simulated",
    ),
    "damage.apply_incarnon_form.base_damage_bonus_is_counted_time": (
        "本次仅计基伤加成；灵化额外攻击、触发与范围/移动等能力、启用及持续时间未计入",
        "Only the base damage bonus is counted this time; extra Incarnon attacks, status, range / mobility abilities, activation and duration are not counted",
    ),
    "damage.apply_incarnon_form.counted_time_heavy_attack_slam_heavy": (
        "本次未计重击、震地、重击震地、虚空尖刺及启用/持续时间；物理伤害词条组合、可选进化攻速暂不支持",
        "Not counted this time: heavy attack, slam, heavy slam, Void spikes, activation / duration; physical damage mod combinations and optional evolution attack speed are not supported yet",
    ),
    "damage.apply_incarnon_form.forced_procs": (
        "；强制异常：{value_1}",
        "; forced procs: {value_1}",
    ),
    "damage.apply_incarnon_form.form_base_form_add_incarnon_to": (
        "形态：基础形态（可用「灵化」切到灵化形态）",
        'Form: base form (add "incarnon" to switch to the Incarnon form)',
    ),
    "damage.apply_incarnon_form.form_base_form_default_weapon_an": (
        "形态：基础形态（默认；该武器有灵化形态，可加「灵化」切换）",
        'Form: base form (default; this weapon has an Incarnon form, add "incarnon" to switch)',
    ),
    "damage.apply_incarnon_form.form_incarnon_form_base": (
        "形态：灵化形态（基础 {value_1}）",
        "Form: Incarnon form (base {value_1})",
    ),
    "damage.apply_incarnon_form.form_melee_incarnon_active_evo_base": (
        "形态：近战灵化（已激活）；EVO I 基伤 +{bonus}%（与基伤 MOD 加算）",
        "Form: melee Incarnon (active); EVO I base damage +{bonus}% (additive with base damage mods)",
    ),
    "damage.apply_incarnon_form.form_native_melee_incarnon_active_normal": (
        "形态：原生近战灵化（已激活，仅普通攻击）；冲击转穿刺，攻速独立 ×{speed_mult}",
        "Form: native melee Incarnon (active, normal attacks only); Impact converted to Puncture, attack speed separately ×{speed_mult}",
    ),
    "damage.apply_incarnon_form.form_native_melee_incarnon_normal_attacks": (
        "形态：原生近战灵化（仅普通攻击）；攻速 +{value_1}%",
        "Form: native melee Incarnon (normal attacks only); +{value_1}% attack speed",
    ),
    "damage.apply_incarnon_form.incarnon_ammo_shots_sustained_dps_assumes": (
        "；灵化弹药 {magazine} 发，持续 DPS 按打空后立即再灵化估算（实际需重新充能，为上限）",
        "; Incarnon ammo {magazine} shots, sustained DPS assumes re-entering Incarnon right after emptying it (needs recharging in practice, so this is an upper bound)",
    ),
    "damage.apply_incarnon_form.no_incarnon_form_data_on_record": (
        "该武器没有已收录的灵化形态数据，仍按基础形态计算",
        "No Incarnon form data on record for this weapon; calculated as the base form",
    ),
    "damage.apply_incarnon_form.radial_segment_radius_resolved_separately": (
        " + 范围段 {value_1}（半径 {value_2}m，单独结算）",
        " + radial segment {value_1} (radius {value_2}m, resolved separately)",
    ),
    "damage.apply_incarnon_form.range_is_informational_extra_attacks_activation": (
        "攻击范围 +{reach} 米仅作说明；额外攻击、启用与持续时间未计入",
        "Range +{reach} m is informational; extra attacks, activation and duration are not modeled",
    ),
    "damage.apply_incarnon_form.ricochet_damage_counted": (
        "；弹跳 ×{bounces}（未计入伤害）",
        "; ricochet ×{bounces} (damage not counted)",
    ),
    "damage.apply_panel_overrides.base_dmg": ("基伤+{v}", "Base Dmg +{v}"),
    "damage.apply_panel_overrides.counted": ("｜未计入：", "｜Not counted: "),
    "damage.apply_panel_overrides.crit_chance": ("暴击率+{value_1}%", "Crit Chance +{value_1}%"),
    "damage.apply_panel_overrides.crit_dmg": ("暴伤+{v}x", "Crit Dmg +{v}x"),
    "damage.apply_panel_overrides.evo": (
        "EVO{tier} {value_2}：{value_3}",
        "EVO{tier} {value_2}: {value_3}",
    ),
    "damage.apply_panel_overrides.evo_conditional_part_counted": (
        "EVO{tier} {value_2}（条件部分未计入）",
        "EVO{tier} {value_2} (conditional part not counted)",
    ),
    "damage.apply_panel_overrides.evo_counted": (
        "EVO{tier} {value_2}：未计入",
        "EVO{tier} {value_2}: not counted",
    ),
    "damage.apply_panel_overrides.evolution_no_matching_option_weapon_or": (
        "进化「{key}」：该武器没有匹配的选项（或所在层已选过 —— 同层只能选一个）",
        'Evolution "{key}": no matching option for this weapon (or that tier already has a pick; only one per tier)',
    ),
    "damage.apply_panel_overrides.fire_rate": ("射速+{value_1}%", "Fire Rate +{value_1}%"),
    "damage.apply_panel_overrides.headshot_dmg": (
        "爆头伤害+{value_1}%",
        "Headshot Dmg +{value_1}%",
    ),
    "damage.apply_panel_overrides.initial_combo": ("初始连击+{v}", "Initial Combo +{v}"),
    "damage.apply_panel_overrides.magazine": ("弹匣+{v}", "Magazine +{v}"),
    "damage.apply_panel_overrides.multishot": ("多重+{v}", "Multishot +{v}"),
    "damage.apply_panel_overrides.screenshot_panel_matched": (
        "截图面板反推 {value_1}",
        "Screenshot panel matched {value_1}",
    ),
    "damage.apply_panel_overrides.status_chance": ("触发+{value_1}%", "Status Chance +{value_1}%"),
    "damage.apply_panel_overrides.unknown_evolution_keyword_available_damage_crit": (
        "未认识的进化关键词「{key}」（可用：基伤/暴击/暴伤/触发/多重/爆头/射速/装填/连击）",
        'Unknown evolution keyword "{key}" (available: damage / crit / critdmg / status / multishot / headshot / firerate / reload / combo)',
    ),
    "damage.apply_panel_overrides.valence_bonus": (
        "回响加成：{elem} +{pct}%（{min}-{max}%）",
        "Valence bonus: {elem} +{pct}% ({min}-{max}%)",
    ),
    "damage.apply_panel_overrides.valence_bonus_element_is_in_rollable": (
        "回响加成元素 {elem} 不在可滚列表里（{value_2}），已按原值应用",
        "Valence bonus element {elem} is not in the rollable list ({value_2}), applied as given",
    ),
    "damage.apply_panel_overrides.valence_bonus_element_specified_estimated_as": (
        "回响加成元素未指定，按 {elem} 估算（可写 赤毒元素名N 指定）",
        "Valence bonus element not specified, estimated as {elem} (specify it with e.g. kuvaheat30)",
    ),
    "damage.apply_panel_overrides.weapon_is_kuva_tenet_coda_weapon": (
        "该武器不是赤毒/信条/终幕系列，无回响加成",
        "This weapon is not a Kuva / Tenet / Coda weapon, no Valence bonus",
    ),
    "damage.attack_rate_label.attack_speed": ("攻击速度", "Attack speed"),
    "damage.attack_rate_label.fire_rate": ("射速", "Fire rate"),
    "damage.cadence_fire_rate.burst_of_shots_between_shots_effective": (
        "点射 {n} 发/次、发间 {d}s：有效射速 = {n}/(1/{value_3} + {value_4}×{d}{value_5}) = {eff} 发/s（面板射速 = 每秒点射次数；wiki Fire Rate §Burst）",
        "Burst of {n} shots, {d}s between shots: effective fire rate = {n}/(1/{value_3} + {value_4}×{d}{value_5}) = {eff} shots/s (panel fire rate = bursts per second; wiki Fire Rate §Burst)",
    ),
    "damage.cadence_fire_rate.charge_effective_fire_rate_charge_fire": (
        "蓄力 {ct_mod}s：有效射速 = 1/(蓄力 + 1/射速) = {eff} 发/s（面板射速 {value_3}；wiki Fire Rate 蓄力武器式）",
        "Charge {ct_mod}s: effective fire rate = 1/(charge + 1/fire rate) = {eff} shots/s (panel fire rate {value_3}; wiki Fire Rate charge-weapon formula)",
    ),
    "damage.cadence_fire_rate.charge_effective_fire_rate_charge_shots": (
        "蓄力 {ct_mod}s：有效射速 = 1/蓄力 = {eff} 发/s（wiki Fire Rate：弓 / Lanka 不另付射速间隔；弓的上弦计入持续 DPS）",
        "Charge {ct_mod}s: effective fire rate = 1/charge = {eff} shots/s (wiki Fire Rate: bows / Lanka pay no fire rate interval; the bow nock is counted in sustained DPS)",
    ),
    "damage.cadence_fire_rate.charge_nock_effective_fire_rate_charge": (
        "蓄力 {ct_mod}s + 上弦 {rl}s：有效射速 = 1/(蓄力 + 装填) = {eff} 发/s（wiki Fire Rate 弓式；弹匣 1，爆发 = 持续）",
        "Charge {ct_mod}s + nock {rl}s: effective fire rate = 1/(charge + reload) = {eff} shots/s (wiki Fire Rate bow formula; magazine 1, burst = sustained)",
    ),
    "damage.cadence_fire_rate.uncharged_taps_nock_is_paid_effective": (
        "未蓄力点按：只付上弦 {rl}s ⇒ 有效射速 = 1/上弦 = {value_2} 发/s，射速加成不加快（wiki 未单列，暂按此口径，未经实测）；持续 DPS = 爆发",
        "Uncharged taps: only the nock {rl}s is paid ⇒ effective fire rate = 1/nock = {value_2} shots/s, fire rate bonuses do not speed it up (not listed separately on the wiki, this basis is provisional and untested); sustained DPS = burst",
    ),
    "damage.calculate_for_card.cannot_be_modified_changes_ignored": (
        "{rate_label}不可修改，增减已忽略",
        "{rate_label} cannot be modified, changes ignored",
    ),
    "damage.calculate_for_card.condition_overload_basis_weapon_wiki_condition": (
        "异况超量类口径：该武器{value_1}（wiki「Condition Overload (Mechanic)」攻击目录）",
        'Condition Overload basis: this weapon {value_1} (wiki "Condition Overload (Mechanic)" attack list)',
    ),
    "damage.calculate_for_card.conversion_order_between_incarnon_form_physical": (
        "古声灵化与物理伤害词条的转换顺序尚未确认，本次不计算该组合{native}",
        "The conversion order between {native}'s Incarnon form and physical damage mods is unconfirmed, this combination is not calculated",
    ),
    "damage.calculate_for_card.corrosive_stacks": (
        "腐蚀{corrosive}层 −{value_2}%",
        "Corrosive {corrosive} stacks −{value_2}%",
    ),
    "damage.calculate_for_card.could_get_weapon_base_data_weapon": (
        "没拿到这把武器的基础数据（武器名为空或数据缺失）",
        "Could not get this weapon's base data (weapon name empty or data missing)",
    ),
    "damage.calculate_for_card.does_benefit_bonus": (
        "不吃此类加成",
        "does not benefit from this bonus",
    ),
    "damage.calculate_for_card.electricity_gas_dot_headshots_take_an": (
        "电/毒气 DoT 爆头另乘落点层 ×{head_landing}（1x 基数 × 爆头加成；wiki Enemy Body Parts §Notes）",
        "Electricity / Gas DoT headshots take an extra landing multiplier ×{head_landing} (1x base × headshot bonus; wiki Enemy Body Parts §Notes)",
    ),
    "damage.calculate_for_card.headshots_also_trigger_explosion_segments_add": (
        "爆头时另有爆炸段（{value_1}），写「爆头」计入含段合计",
        'Headshots also trigger explosion segments ({value_1}); add "headshot" to include them in the segment total',
    ),
    "damage.calculate_for_card.heat_armor_strip": ("火剥甲 −50%", "Heat armor strip −50%"),
    "damage.calculate_for_card.heavy_slam_est": ("重击震地（估算）", "Heavy Slam (est.)"),
    "damage.calculate_for_card.how_incarnon_attack_speed_stacks_other": (
        "{native_zh}灵化攻速与其它攻速加成的叠加方式尚未确认",
        "How {native_zh}'s Incarnon attack speed stacks with other attack speed bonuses is unconfirmed",
    ),
    "damage.calculate_for_card.how_optional_evolution_attack_speed_stacks": (
        "{native_zh}可选进化攻速的叠加方式尚未确认，本次不计算该组合",
        "How {native_zh}'s optional evolution attack speed stacks is unconfirmed, this combination is not calculated",
    ),
    "damage.calculate_for_card.incarnon_form_currently_supports_normal_attacks": (
        "{native_zh}灵化目前仅支持普通攻击，重击与震地形态尚未收录",
        "{native_zh}'s Incarnon form currently supports normal attacks only; heavy attack and slam forms are not recorded yet",
    ),
    "damage.calculate_for_card.incl": ("含{rate_label} {fr_pct}%", "incl. {rate_label} {fr_pct}%"),
    "damage.calculate_for_card.incl_fire_rate_bow_crossbow_fire": (
        "含射速 {fr_pct}%（弓/弩：射速 MOD {fr_mod}% ×2）",
        "incl. fire rate {fr_pct}% (bow / crossbow: fire rate mod {fr_mod}% ×2)",
    ),
    "damage.calculate_for_card.initial_combo_is_combo_floor_counted": (
        "初始连击 {value_1} 是连击数下限：按 max(连击 {value_2}, 初始 {value_1}) = {combo_eff} 计，不与连击数相加（wiki Melee）",
        "Initial combo {value_1} is the combo floor: counted as max(combo {value_2}, initial {value_1}) = {combo_eff}, not added to the combo count (wiki Melee)",
    ),
    "damage.calculate_for_card.no_heavy_attack_data_weapon_melee": (
        "该武器没有重击数据（只有近战有）",
        "No heavy attack data for this weapon (melee only)",
    ),
    "damage.calculate_for_card.radial_damage": ("范围伤害", "Radial Damage"),
    "damage.calculate_for_card.remove_evolution_fire_rate_argument_or": (
        "移除进化射速参数，或加「基础形态」查看现有基础形态计算。",
        'Remove the evolution fire rate argument, or add "base form" to see the existing base-form calculation.',
    ),
    "damage.calculate_for_card.remove_heavy_to_see_normal_attack": (
        "移除「重击」查看普通攻击，或加「基础形态」计算重击。",
        'Remove "heavy" to see the normal attack, or add "base form" to calculate the heavy attack.',
    ),
    "damage.calculate_for_card.remove_impact_puncture_slash_damage_bonuses": (
        "移除冲击/穿刺/切割增伤或物理转换词条，或加「基础形态」计算。",
        'Remove Impact / Puncture / Slash damage bonuses or physical conversion mods, or add "base form" to calculate.',
    ),
    "damage.calculate_for_card.remove_other_attack_speed_bonuses_or": (
        "移除其它攻速加成，或加「基础形态」计算。",
        'Remove other attack speed bonuses, or add "base form" to calculate.',
    ),
    "damage.calculate_for_card.separate_multiplier_added_to_base_damage": (
        "为独立乘区（不与基伤 MOD 相加）",
        "has a separate multiplier (not added to base damage mods)",
    ),
    "damage.calculate_for_card.simulor_type_orb_multishot_currently_pre": (
        "拟成枪系多重（当前 ×{ms}）= 出膛预合并：只一次爆炸，伤害 × min(多重, {orb_cap}) = ×{seg_ms}（期望值），暴击 / 触发按一次判定；合并伤害、奇点 DoT 不吃多重、未计入 DPS（wiki Synoid Simulor：240/480/720/960，上限 960；普通拟成枪按同机制 200/400/600/800 属推论）",
        "Simulor-type orb multishot (currently ×{ms}) = pre-merged on launch: only one explosion, damage × min(multishot, {orb_cap}) = ×{seg_ms} (expected value); crit / status are rolled once; merged damage and singularity DoT do not scale with multishot and are not included in DPS (wiki Synoid Simulor: 240/480/720/960, capped at 960; the regular Simulor is inferred to follow the same mechanism at 200/400/600/800)",
    ),
    "damage.calculate_for_card.slam_attack_est": ("震地攻击（估算）", "Slam Attack (est.)"),
    "damage.card_lines.adaptation_sentient_stacks_effective_damage_void": (
        "· 适应\u3000Sentient {levels} 层：{who} → 有效伤害 ×{factor}（虚空伤害可重置适应）",
        "· Adaptation\u3000Sentient {levels} stacks: {who} → effective damage ×{factor} (Void damage can reset adaptation)",
    ),
    "damage.card_lines.additive": ("{tag_rate}·加算", "{tag_rate} · additive"),
    "damage.card_lines.affected_by_condition_overload": (
        "吃异况超量",
        "affected by Condition Overload",
    ),
    "damage.card_lines.aiming_effects_use_standalone_engine": (
        "· 瞄准触发由独立引擎计算",
        "· Aiming effects use the standalone engine",
    ),
    "damage.card_lines.arcane_rank": (
        "· 赋能\u3000{name} · {rank} 级",
        "· Arcane\u3000{name} · Rank {rank}",
    ),
    "damage.card_lines.armor_strip_armor_reduction": (
        "· 剥甲\u3000{value_1} → 护甲 {armor}→{armor_eff}（减免 {value_4}%→{value_5}%）",
        "· Armor Strip\u3000{value_1} → Armor {armor}→{armor_eff} (reduction {value_4}%→{value_5}%)",
    ),
    "damage.card_lines.attacks": ("次/秒", "attacks/s"),
    "damage.card_lines.avg_hits": ("平均命中 {shots} 次", "avg {shots} hits"),
    "damage.card_lines.avg_shots": ("平均 {shots} 发", "avg {shots} shots"),
    "damage.card_lines.base_dmg": ("基伤{base_dmg}%", "Base Dmg {base_dmg}%"),
    "damage.card_lines.base_dmg_additive": ("基伤·加算", "Base Dmg · additive"),
    "damage.card_lines.base_dmg_group_heavy_attacks": (
        "基伤组·仅重击",
        "Base Dmg group · heavy attacks only",
    ),
    "damage.card_lines.base_dmg_group_per_status_type": (
        "基伤组·按异常种类数",
        "Base Dmg group · per status type",
    ),
    "damage.card_lines.body": ("身体", "body"),
    "damage.card_lines.body_2": ("躯干", "Body"),
    "damage.card_lines.bonus_applied_in_build": (
        "\u3000本配卡吃到加成的：{value_1}",
        "\u3000Bonus applied in this build: {value_1}",
    ),
    "damage.card_lines.breakdown": ("· 明细\u3000", "· Breakdown\u3000"),
    "damage.card_lines.build": ("· 配卡\u3000{value_1}", "· Build\u3000{value_1}"),
    "damage.card_lines.built_in_estimate": ("· 内置估算", "· Built-in estimate"),
    "damage.card_lines.burst_dps_crit": (
        "◆ 爆发 DPS：{value_1}（含暴击）{value_2}",
        "◆ Burst DPS: {value_1} (with crit){value_2}",
    ),
    "damage.card_lines.burst_dps_crit_direct_hit_summed": (
        "◆ 爆发 DPS：{crit}（含暴击）{value_2}｜直击 0，按含段合计",
        "◆ Burst DPS: {crit} (with crit){value_2}｜Direct hit 0, summed over segments",
    ),
    "damage.card_lines.by_build": ("（本配卡没用到）", "(not used by this build)"),
    "damage.card_lines.cannot_be_modified_ignored": (
        "{tag_rate}·不可修改，已忽略",
        "{tag_rate} · cannot be modified, ignored",
    ),
    "damage.card_lines.cold_at_max_stacks_frozen_of": (
        "冰满层冻结 {value_1}% 时间（+1.0/阶梯均值 +{cm_bonus}暴伤）",
        "Cold at max stacks, frozen {value_1}% of the time (+1.0 / stepped avg +{cm_bonus} crit dmg)",
    ),
    "damage.card_lines.cold_crit_dmg": ("冰 +{cm_bonus}暴伤", "Cold +{cm_bonus} crit dmg"),
    "damage.card_lines.combined": ("合成 {value_1}", "Combined {value_1}"),
    "damage.card_lines.condition_overload_counted_as_status_types": (
        "· 异况超量类\u3000按目标身上 {status_types} 种异常计（用「异常N」改）",
        '· Condition Overload\u3000Counted as {status_types} status types on the target (change with "status N")',
    ),
    "damage.card_lines.conditional_counted": (
        "· 条件触发\u3000未计入：{c}",
        "· Conditional\u3000Not counted: {c}",
    ),
    "damage.card_lines.conditional_effects_counted": (
        "含条件触发(未计入)",
        "Has conditional effects (not counted)",
    ),
    "damage.card_lines.conditional_effects_galvanized_stacks_counted": (
        "含条件触发(镀层已计入)",
        "Has conditional effects (Galvanized stacks counted)",
    ),
    "damage.card_lines.conditional_more_conditional_effects_counted": (
        "· 条件触发\u3000…另有 {value_1} 条条件触发未计入",
        "· Conditional\u3000…and {value_1} more conditional effects not counted",
    ),
    "damage.card_lines.conditional_triggers_stacks_unmodeled": (
        "\u3000条件触发和叠层未计入",
        "\u3000Conditional triggers and stacks are unmodeled",
    ),
    "damage.card_lines.corrosive_strips_armor": (
        "腐蚀剥甲 {value_1}%",
        "Corrosive strips {value_1}% armor",
    ),
    "damage.card_lines.counted": ("{name}（未计入）", "{name} (not counted)"),
    "damage.card_lines.crit": ("｜{value_1}（含暴击）", "｜{value_1} (with crit)"),
    "damage.card_lines.crit_2": (
        "· {lab}\u3000{value_2}（含暴击）{crit_txt}",
        "· {lab}\u3000{value_2} (with crit){crit_txt}",
    ),
    "damage.card_lines.crit_chance": ("暴率+{crit_chance}%", "Crit Chance +{crit_chance}%"),
    "damage.card_lines.crit_chance_additive": ("暴率·加算", "Crit Chance · additive"),
    "damage.card_lines.crit_chance_scales_combo_multiplier": (
        "暴率·随连击倍率",
        "Crit Chance · scales with combo multiplier",
    ),
    "damage.card_lines.crit_dmg": ("暴伤+{crit_dmg}%", "Crit Dmg +{crit_dmg}%"),
    "damage.card_lines.crit_dmg_additive": ("暴伤·加算", "Crit Dmg · additive"),
    "damage.card_lines.crit_expectation_crit_chance_crit_dmg": (
        "· 暴击期望\u3000×{crit_exp}（暴率 {value_2}% ×暴伤 {crit_cm}）｜{hit_label} {value_5}",
        "· Crit expectation\u3000×{crit_exp} (crit chance {value_2}% × crit dmg {crit_cm})｜{hit_label} {value_5}",
    ),
    "damage.card_lines.dot": ("DoT：{det}", "DoT: {det}"),
    "damage.card_lines.dot_tick_value_counted_in_dps": (
        "持续伤害单跳值，未计入 DPS",
        "DoT tick value, not counted in DPS",
    ),
    "damage.card_lines.effective": (
        "（有效 {fr_eff} {rate_unit}）",
        " (effective {fr_eff} {rate_unit})",
    ),
    "damage.card_lines.elements_pair_in_heat_cold_electricity": (
        "※ 元素合成口径按火、冰、电、毒配对。游戏内组合受 MOD 槽位顺序和自带元素影响。",
        "※ Elements pair in Heat, Cold, Electricity and Toxin order. In-game combinations depend on MOD slot order and innate elements.",
    ),
    "damage.card_lines.elements_summed_then_combined": (
        "元素·先相加后合成",
        "Elements · summed then combined",
    ),
    "damage.card_lines.enemy_base_lv_hp": (
        "\u3000敌人：{nm}（基准 {value_2} 级 / 血量 {value_3}{value_4}{value_5}）",
        "\u3000Enemy: {nm} (base Lv {value_2} / HP {value_3}{value_4}{value_5})",
    ),
    "damage.card_lines.faction": ("派系+{faction_dmg}%", "Faction +{faction_dmg}%"),
    "damage.card_lines.faction_separate_multiplier": (
        "派系·独立乘区",
        "Faction · separate multiplier",
    ),
    "damage.card_lines.faction_weakness_resists": (
        "· 派系弱点\u3000{weak_txt} ×1.5｜抗性：{res_txt} ×0.5",
        "· Faction weakness\u3000{weak_txt} ×1.5｜Resists: {res_txt} ×0.5",
    ),
    "damage.card_lines.final_crit_mult": (
        "最终暴伤+{final_crit_bonus}倍",
        "Final Crit Mult +{final_crit_bonus}x",
    ),
    "damage.card_lines.fire_rate": ("射速", "Fire Rate"),
    "damage.card_lines.form": ("· 形态\u3000{value_1}", "· Form\u3000{value_1}"),
    "damage.card_lines.galvanized_stacks_counted": (
        "· 镀层\u3000堆叠已计入：{value_1}{value_2}",
        "· Galvanized\u3000Stacks counted: {value_1}{value_2}",
    ),
    "damage.card_lines.head": ("爆头", "head"),
    "damage.card_lines.head_crit": ("与暴击爆头", " and head crit"),
    "damage.card_lines.headshot_basis": (
        "\u3000爆头口径：{basis}",
        "\u3000Headshot basis: {basis}",
    ),
    "damage.card_lines.headshot_expectation_crit_headshot_mult": (
        "· 爆头期望\u3000{value_1}（含暴击{value_2}；爆头倍率 ×{head_mult}）",
        "· Headshot expectation\u3000{value_1} (with crit{value_2}; headshot mult ×{head_mult})",
    ),
    "damage.card_lines.headshot_mult": (
        "爆头倍率+{headshot_bonus}%",
        "Headshot Mult +{headshot_bonus}%",
    ),
    "damage.card_lines.headshot_mult_2": ("爆头倍率", "Headshot Mult"),
    "damage.card_lines.headshots": ("爆头", "Headshots"),
    "damage.card_lines.heat_stacks": (
        "火 {heat_stacks} 层{value_2}",
        "Heat {heat_stacks} stacks{value_2}",
    ),
    "damage.card_lines.heavy_attack_combo_per_hit_crit": (
        "· 重击\u3000连击 {combo_hits} → ×{multiplier}｜单次命中 {health}｜含暴击 {health_crit}｜爆头 {head}（重击会清空连击数）",
        "· Heavy Attack\u3000Combo {combo_hits} → ×{multiplier}｜Per hit {health}｜With crit {health_crit}｜Headshot {head} (heavy attacks reset the combo count)",
    ),
    "damage.card_lines.hits": ("次命中", "hits"),
    "damage.card_lines.hits_to_break": ("命中 {count} 次打穿", "{count} hits to break"),
    "damage.card_lines.hits_to_kill": ("击杀所需命中次数", "hits to kill"),
    "damage.card_lines.how_to_fix": ("※ ⚠ 怎么改：{value_1}", "※ ⚠ How to fix: {value_1}"),
    "damage.card_lines.hp": ("血量 {hp}", "HP {hp}"),
    "damage.card_lines.initial_combo_floor": ("初始连击·下限", "Initial Combo · floor"),
    "damage.card_lines.initial_combo_is_floor_reset_it": (
        "\u3000初始连击 {initial_combo} 是下限（清空后按每秒 40 回到该值），不与连击数相加",
        "\u3000Initial combo {initial_combo} is a floor (after a reset it returns to that value at 40 per second), not added to the combo count",
    ),
    "damage.card_lines.input": ("◆ 输入", "◆ Input"),
    "damage.card_lines.kills_crit_expectation_target": (
        "◆ 击杀：{count}（{hit}、含暴击期望）｜目标{pool}",
        "◆ Kills: {count} ({hit}, with crit expectation)｜Target {pool}",
    ),
    "damage.card_lines.magazine_capacity": ("弹匣容量", "Magazine capacity"),
    "damage.card_lines.magnetic_stacks_vs_shield": (
        "磁力{magnetic}层（对盾 ×{mag_mult}）",
        "Magnetic {magnetic} stacks (vs shield ×{mag_mult})",
    ),
    "damage.card_lines.main": ("主段 {main}", "Main {main}"),
    "damage.card_lines.manual_range_spread_armor_strip_settings": (
        "※ 手填距离、散布和剥甲参数仅供独立复算",
        "※ Manual range, spread and armor strip settings require standalone replay",
    ),
    "damage.card_lines.mods": ("· MOD\u3000", "· Mods\u3000"),
    "damage.card_lines.more_attack_segments_omitted": (
        "· 另有 {value_1} 个攻击段未列出",
        "· {value_1} more attack segments omitted",
    ),
    "damage.card_lines.multishot": ("多重+{multishot}%", "Multishot +{multishot}%"),
    "damage.card_lines.multishot_additive": ("多重·加算", "Multishot · additive"),
    "damage.card_lines.no_crit": ("｜{pt}（无暴击）", "｜{pt} (no crit)"),
    "damage.card_lines.no_multishot": ("不吃多重", "no multishot"),
    "damage.card_lines.notes": ("· 说明\u3000{nz}", "· Notes\u3000{nz}"),
    "damage.card_lines.notes_2": ("\u3000备注", "\u3000Notes"),
    "damage.card_lines.overguard": ("超宏 {pool} → ", "Overguard {pool} → "),
    "damage.card_lines.overguard_pool": (
        "｜超宏池 {pool} → {hits}",
        "｜Overguard pool {pool} → {hits}",
    ),
    "damage.card_lines.panel_base_dmg_crit": (
        "· 面板\u3000基伤 {value_1}{value_2}｜暴击 {value_3}% ×{cm}｜{rate_label} {fr_txt}{value_7}{value_8}",
        "· Panel\u3000Base dmg {value_1}{value_2}｜Crit {value_3}% ×{cm}｜{rate_label} {fr_txt}{value_7}{value_8}",
    ),
    "damage.card_lines.panel_basis_base_damage_in_table": (
        "· 面板口径\u3000本表基础伤害含多段合并（{value_1}）——下限请以「含段合计」行拆分为准",
        '· Panel basis\u3000Base damage in this table merges multiple segments ({value_1}) — for the floor, use the split in the "Total with segments" row',
    ),
    "damage.card_lines.panel_basis_main_segment_of_table": (
        "· 面板口径\u3000本表主段 = 灵化普通攻击",
        "· Panel basis\u3000Main segment of this table = Incarnon normal attack",
    ),
    "damage.card_lines.panel_basis_main_segment_of_table_2": (
        "· 面板口径\u3000本表主段 = {basis_name}（该武器另有段：{value_2}）",
        "· Panel basis\u3000Main segment of this table = {basis_name} (other segments on this weapon: {value_2})",
    ),
    "damage.card_lines.passive_headshot_bonus": (
        "\u3000常驻爆头加成 +{head}%",
        "\u3000Passive headshot bonus +{head}%",
    ),
    "damage.card_lines.passive_reload_speed": (
        "\u3000常驻装填速度 +{reload}%",
        "\u3000Passive reload speed +{reload}%",
    ),
    "damage.card_lines.pcs": ("颗", "pcs"),
    "damage.card_lines.per_attack": ("每次攻击", "Per attack"),
    "damage.card_lines.per_hit": ("单次命中", "Per Hit"),
    "damage.card_lines.per_shot": ("单发", "Per Shot"),
    "damage.card_lines.per_shot_2": ("单发", "Per shot"),
    "damage.card_lines.per_trigger_multishot": (
        "每次扳机（多重 ×{mult}）",
        "Per trigger (multishot ×{mult})",
    ),
    "damage.card_lines.physical_conversion_total_unchanged": (
        "物理转换·总量不变",
        "Physical conversion · total unchanged",
    ),
    "damage.card_lines.physical_same_type": ("物理·仅同类型", "Physical · same type only"),
    "damage.card_lines.practical_dps_direct_dot": (
        "◆ 实战 DPS：≈ {dps_total}｜直伤 {dps_direct} + DoT {dps_dot}",
        "◆ Practical DPS: ≈ {dps_total}｜Direct {dps_direct} + DoT {dps_dot}",
    ),
    "damage.card_lines.practical_dps_short_bursts_reset_drop": (
        "◆ 实战 DPS（短点射重置降速）：≈ {dps_total}｜直伤 {dps_direct} + DoT {dps_dot}（按起始射速，未计停火间隙）",
        "◆ Practical DPS (short bursts reset the drop): ≈ {dps_total}｜Direct {dps_direct} + DoT {dps_dot} (at starting fire rate, pauses not counted)",
    ),
    "damage.card_lines.procs": (
        "{value_1}%（{procs_per_sec} 次/秒）",
        "{value_1}% ({procs_per_sec} procs/s)",
    ),
    "damage.card_lines.procs_2": ("· 触发\u3000", "· Procs\u3000"),
    "damage.card_lines.punch_through_converted_to_dps": (
        "穿透 +{punch_through} 米（未折算 DPS）",
        "Punch Through +{punch_through} m (not converted to DPS)",
    ),
    "damage.card_lines.puncture_crit_chance": (
        "穿刺 +{value_1}%暴率",
        "Puncture +{value_1}% crit chance",
    ),
    "damage.card_lines.radius": ("半径 {radius_m}m", "radius {radius_m}m"),
    "damage.card_lines.reason": ("◆ 原因：{value_1}", "◆ Reason: {value_1}"),
    "damage.card_lines.reload_speed": ("装填速度", "Reload speed"),
    "damage.card_lines.same_as_normal": ("同普通", "same as normal"),
    "damage.card_lines.segment_crit": (
        "\u3000段\u3000{hit_label}\u3000含暴击{value_2}{value_3}",
        "\u3000Segment\u3000{hit_label}\u3000With Crit{value_2}{value_3}",
    ),
    "damage.card_lines.segments_incl_element_faction_armor": (
        "◆ 分段（{value_1} 段{value_2}，含元素/派系/护甲）",
        "◆ Segments ({value_1}{value_2}, incl. element / faction / armor)",
    ),
    "damage.card_lines.segments_separate_hit_instances_each_using": (
        "\u3000段是独立命中实例，各吃同一套 MOD 乘区；范围段按命中中心（100%）计，边缘会衰减",
        "\u3000Segments are separate hit instances, each using the same MOD multipliers; area segments count the hit center (100%), edges fall off",
    ),
    "damage.card_lines.shield_hits": (
        "护盾 {shield_hp}（{shield_shots} 次命中） → ",
        "Shield {shield_hp} ({shield_shots} hits) → ",
    ),
    "damage.card_lines.shots": ("发/s", "shots/s"),
    "damage.card_lines.shots_to_break": ("{count} 发打穿", "{count} shots to break"),
    "damage.card_lines.shots_to_kill": ("击杀发数", "shots-to-kill"),
    "damage.card_lines.similar": ("· 同类候选\u3000", "· Similar\u3000"),
    "damage.card_lines.special_checks": ("◆ 专项判定", "◆ Special Checks"),
    "damage.card_lines.stance": ("{name}（架势）", "{name} (Stance)"),
    "damage.card_lines.stance_per_hit": (
        "· 架势\u3000{value_1}（{combo}） 每段 ×{mult}{value_4}",
        "· Stance\u3000{value_1} ({combo}) ×{mult} per hit{value_4}",
    ),
    "damage.card_lines.status_bonus": (
        "· 状态加伤\u3000{value_1}",
        "· Status bonus\u3000{value_1}",
    ),
    "damage.card_lines.status_chance_scales_combo_multiplier": (
        "触发率·随连击倍率",
        "Status Chance · scales with combo multiplier",
    ),
    "damage.card_lines.status_damage_adds_no_direct_damage": (
        "状态伤害·不增加直伤",
        "Status Damage · adds no direct damage",
    ),
    "damage.card_lines.status_dot": ("· 异常 DoT\u3000", "· Status DoT\u3000"),
    "damage.card_lines.steel_path_enemy_health_shield_armor": (
        "· 钢路\u3000敌人血量/护盾 ×2.5（护甲已不加成），影响{kill_count}，伤害数值照常计算",
        "· Steel Path\u3000Enemy health / shield ×2.5 (armor no longer scales), affects {kill_count}",
    ),
    "damage.card_lines.sustained_dps": (
        "◆ 持续 DPS：≈ {sus}{value_2}",
        "◆ Sustained DPS: ≈ {sus}{value_2}",
    ),
    "damage.card_lines.sustained_dps_reload_cycle": (
        "◆ 持续 DPS：≈ {sus}{value_2} + 装填 {reload}s 循环）",
        "◆ Sustained DPS: ≈ {sus}{value_2} + {reload}s reload cycle)",
    ),
    "damage.card_lines.target_lv_armor": (
        "· 目标\u3000{fac_name} {level}级｜护甲 {armor}{value_4}",
        "· Target\u3000{fac_name} Lv {level}｜Armor {armor}{value_4}",
    ),
    "damage.card_lines.total_crit_expectation": (
        "（6s 总量，含暴击期望）",
        " (6s total, with crit expectation)",
    ),
    "damage.card_lines.total_segments_crit": (
        "· 含段合计\u3000{total}（含暴击）＝{value_2}",
        "· Total with segments\u3000{total} (with crit) = {value_2}",
    ),
    "damage.card_lines.unrecognized_ignored": (
        "◆ 未识别（已忽略）：{value_1}",
        "◆ Unrecognized (ignored): {value_1}",
    ),
    "damage.card_lines.unrecognized_ignored_in_mod_name_table": (
        "※ ⚠ 未识别（已忽略）：{value_1}；该词条没进 MOD 名表，如有误请换官方名再试",
        "※ ⚠ Unrecognized (ignored): {value_1}; not in the MOD name table, if wrong please retry with the official name",
    ),
    "damage.card_lines.value": ("{value_1}+{pct}%", "{value_1} +{pct}%"),
    "damage.card_lines.value_2": ("{seconds} 秒", "{seconds} s"),
    "damage.card_lines.value_3": ("{name}（{value_2}）", "{name} ({value_2})"),
    "damage.card_lines.value_4": ("{name}（{tag}{total}）", "{name} ({tag} {total})"),
    "damage.card_lines.viral_stacks": (
        "病毒 {viral_stacks} 层 ×{viral_mult}",
        "Viral {viral_stacks} stacks ×{viral_mult}",
    ),
    "damage.card_lines.viral_stacks_vs_health": (
        "病毒{viral}层（对血 ×{viral_mult}）",
        "Viral {viral} stacks (vs health ×{viral_mult})",
    ),
    "damage.card_lines.vs_health_no_crit": (
        "· 对血\u3000{health}（无暴击）",
        "· vs Health\u3000{health} (no crit)",
    ),
    "damage.card_lines.vs_overguard_crit_magnetic_overguard_ignores": (
        "· 对超宏\u3000{damage}（含暴击 {crit}）｜磁力 ×{mag_mult}｜超宏不吃护甲与派系弱点、免疫异常（虚空 +50%）",
        "· vs Overguard\u3000{damage} (with crit {crit})｜Magnetic ×{mag_mult}｜Overguard ignores armor and faction weakness, is immune to status (Void +50%)",
    ),
    "damage.card_lines.vs_shield": ("· 对盾\u3000{shield}", "· vs Shield\u3000{shield}"),
    "damage.card_lines.weapon_mr": (
        "· 武器\u3000{value_1}（{name}）｜MR{value_3}",
        "· Weapon\u3000{name}｜MR{value_3}{value_1}",
    ),
    "damage.damage_reply.check_equipment_names_ranks": (
        "请核对装备名称和等级",
        "Check the equipment names and ranks",
    ),
    "damage.damage_reply.damage_bramma_vs_heavy_gunner_serration": (
        "伤害 布拉玛 对 重机枪手 100级 膛线 分裂膛室 地狱火 电90",
        "damage Bramma vs Heavy Gunner 100 Serration Split Chamber Hellfire electricity90",
    ),
    "damage.damage_reply.how_to_fix_resend_different_wording": (
        "※ ⚠ 怎么改：换个写法重发；仍出错请把这条指令原文反馈给管理员",
        "※ ⚠ How to fix: resend with different wording; if it still fails, report the exact command to an admin",
    ),
    "damage.damage_reply.how_to_fix_retry_full_official": (
        "※ ⚠ 怎么改：换英文名或完整中文名再试，例如「Kuva Bramma / 赤毒布拉玛」",
        '※ ⚠ How to fix: retry with the full official name, e.g. "Kuva Bramma"',
    ),
    "damage.damage_reply.input_weapon_recognised_mods": (
        "◆ 输入：武器 {query}｜已识别 MOD：{value_2}",
        "◆ Input: weapon {query}｜recognised MODs: {value_2}",
    ),
    "damage.damage_reply.reason_calculation_error_internal_error_details": (
        "◆ 原因：计算出错（内部错误，详情已写入日志）",
        "◆ Reason: calculation error (internal error, details are in the log)",
    ),
    "damage.damage_reply.reason_found_in_weapon_library": (
        "◆ 原因：武器库里没找到「{shown}」",
        '◆ Reason: "{shown}" was not found in the weapon library',
    ),
    "damage.damage_reply.send_example": ("照示例发", "Send the example"),
    "damage.damage_reply.unrecognised_words": (
        "◆ 没认出来的词：{miss}",
        "◆ Unrecognised words: {miss}",
    ),
    "damage.damage_reply.value": ("；", ". "),
    "damage.damage_result.damage_calculator": ("伤害计算", "Damage Calculator"),
    "damage.damage_result.damage_vs": ("伤害 {name} 对 ", "damage {name} vs "),
    "damage.damage_result.recalculate_vs_another_enemy": (
        "换敌人复算",
        "Recalculate vs another enemy",
    ),
    "damage.defense_labels.native_shields": ("原生护盾", "Native shields"),
    "damage.defense_labels.no_overguard": ("去超宏", "No Overguard"),
    "damage.defense_labels.no_shields": ("无盾", "No shields"),
    "damage.defense_labels.overguard_enabled": ("带超宏", "Overguard enabled"),
    "damage.defense_labels.simulated_shields_base": (
        "模拟有盾（基准 {shield_override}）",
        "Simulated shields ({shield_override} base)",
    ),
    "damage.disclaimer": (
        "※ ⚠ 伤害为估算值，以游戏内表现为准。",
        "※ ⚠ Estimated damage may differ in-game.",
    ),
    "damage.eligible_mods.duplicate_mod_counted_once": (
        "{label}：重复 MOD，只计第一张",
        "{label}: duplicate mod, counted once",
    ),
    "damage.eligible_mods.incompatible_counted": (
        "{label}：不适用于{value_2}（{compat}），未计入",
        "{label}: incompatible with {value_2} ({compat}), not counted",
    ),
    "damage.eligible_mods.mutually_exclusive_counted": (
        "{label}：与{other}互斥，只计{other}",
        "{label}: mutually exclusive with {other}, only {other} counted",
    ),
    "damage.enemy_miss_line.calculated_as_an_unspecified_enemy": (
        "，已按未指定敌人（{value_1}）计算",
        ", calculated as an unspecified enemy ({value_1})",
    ),
    "damage.enemy_miss_line.ignored_calculated_using": (
        "（已忽略），按「{value_1}」计算",
        ' (ignored), calculated using "{value_1}"',
    ),
    "damage.enemy_miss_line.is_in_common_enemy_list_available": (
        "⚠ 「{name}」不在常用敌人表{how}；可用的有：{value_3}",
        '⚠ "{name}" is not in the common enemy list{how}; available: {value_3}',
    ),
    "damage.fire_rate_ramp_note.duplex_trigger_first_shot_fires_on": (
        "※ 双发扳机：按下打出第一发、松开时打出第二发，以上按面板射速估算",
        "※ Duplex trigger: the first shot fires on press and the second on release; the above is estimated from the panel fire rate",
    ),
    "damage.fire_rate_ramp_note.incarnon_form_while_trigger_is_held": (
        "※ 灵化形态按住扳机时射速在 {n} 发内由 100% 线性降到 {floor}（停火重置）：爆发 DPS 按起始射速；实战 / 持续 DPS 按按住扳机打空弹池计入降速",
        "※ Incarnon form: while the trigger is held, fire rate drops linearly from 100% to {floor} over {n} shots (resets when you stop firing): burst DPS uses the starting fire rate; practical / sustained DPS accounts for the drop while emptying the magazine",
    ),
    "damage.fire_rate_ramp_note.spools_up_when_firing_shot_at": (
        "※ 开火需起转：第 1 发 {st}% 射速、每发 +{inc}%，第 {k} 发满速（wiki）；爆发 DPS 按满速，实战 / 持续 DPS 计入每个弹匣开头的起转（换弹后按重新起转计）",
        "※ Spools up when firing: shot 1 at {st}% fire rate, +{inc}% per shot, full speed at shot {k} (wiki); burst DPS uses full speed, practical / sustained DPS includes the spool-up at the start of each magazine (re-spools after reload)",
    ),
    "damage.fire_rate_ramp_note.weapon_spools_up_when_firing_reaching": (
        "※ 该武器开火时需起转，约 {value_1} 发后到满速（起始射速无公开数据），以上按满速估算，短点射时实际更低",
        "※ This weapon spools up when firing, reaching full speed after about {value_1} shots (starting fire rate is not public); the above assumes full speed, so short bursts are lower in practice",
    ),
    "damage.h_damage.uses_selected_loadout": ("按所选配装计算", "Uses the selected loadout"),
    "damage.headshot_profile.can_trigger_it": ("{faction} 可触发", "{faction} can trigger it"),
    "damage.headshot_profile.critical_headshots_counted": (
        "未计暴击爆头（{why}",
        "critical headshots not counted ({why}",
    ),
    "damage.headshot_profile.enemy_head": (
        "该敌人头部 ×{base}（{value_2}）",
        "Enemy head ×{base} ({value_2})",
    ),
    "damage.headshot_profile.enemy_head_extra_crit_chance": (
        "；该敌人头部另加暴击率 +{value_1}%）",
        "; this enemy's head has extra crit chance +{value_1}%)",
    ),
    "damage.headshot_profile.enemy_no_head_weak_point_so": (
        "该敌人没有头部弱点，爆头不成立，按身体计（{value_1}）",
        "This enemy has no head weak point, so headshots do not apply and body damage is used ({value_1})",
    ),
    "damage.headshot_profile.enemy_unclassified_treated_as_humanoid": (
        "；该敌人未分类，按人形计",
        "; enemy unclassified, treated as humanoid",
    ),
    "damage.headshot_profile.flying_units_such_as_osprey_can": (
        "；Osprey 等飞行单位实际可触发",
        "; flying units such as Osprey can actually trigger it",
    ),
    "damage.headshot_profile.head": ("头部 ×{base}", "head ×{base}"),
    "damage.headshot_profile.headshot_bonus": (
        " ×(1+{value_1}% 爆头加成)",
        " ×(1+{value_1}% headshot bonus)",
    ),
    "damage.headshot_profile.humanoid_ground_units_cannot_trigger_it": (
        "{faction} 人形/地面单位不触发",
        "{faction} humanoid / ground units cannot trigger it",
    ),
    "damage.headshot_profile.incl_weapon_innate": (
        "（含武器自带 +{value_1}%）",
        " (incl. weapon innate +{value_1}%)",
    ),
    "damage.headshot_profile.includes_critical_headshots_head_crits_use": (
        "含暴击爆头（头部暴击时暴伤 ×2；{why}",
        "includes critical headshots (head crits use ×2 crit damage; {why}",
    ),
    "damage.headshot_profile.marked_per_enemy": ("该敌人逐条标注", "marked per enemy"),
    "damage.headshot_profile.no_critical_headshot": ("无暴击爆头", "no critical headshot"),
    "damage.headshot_profile.no_critical_headshots_against_corpus_humanoids": (
        "，对 Corpus 人形无暴击爆头）",
        ", no critical headshots against Corpus humanoids)",
    ),
    "damage.headshot_profile.value": ("{value_1}{value_2}", "{value_1}{value_2}"),
    "damage.headshot_profile.value_2": ("）", ")"),
    "damage.headshot_profile.weapon_innate_separate_multiplier": (
        " ×{value_1}（武器自带，独立乘算）",
        " ×{value_1} (weapon innate, separate multiplier)",
    ),
    "damage.headshot_profile.weapon_own_head_cannot_trigger_it": (
        "武器自带头部 ×{base}，不触发",
        "weapon's own head ×{base}, cannot trigger it",
    ),
    "damage.headshot_profile.weapon_own_head_multiplier_replacing_enemy": (
        "武器自带头部倍率 ×{base}，替换敌人头部倍率 ×{part_base}（爆头加成照乘；{value_3}）",
        "Weapon's own head multiplier ×{base}, replacing the enemy head multiplier ×{part_base} (headshot bonuses still apply; {value_3})",
    ),
    "damage.headshot_profile.whether_can_critical_headshot_is_unverified": (
        "{value_1} 能否暴击爆头未核实",
        "whether {value_1} can critical-headshot is unverified",
    ),
    "damage.help.aerial_ground": (
        "· 空战 / 地面\u3000Archgun 双部署：默认地面・大气；空战用空战面板",
        "· aerial / ground\u3000Archgun deployment: defaults to ground / atmosphere",
    ),
    "damage.help.alt_fire_charged_uncharged_semi_auto_auto": (
        "· 副开火 / 蓄力 / 未蓄力 / 半自动 / 全自动\u3000切到该形态的整套面板与范围段，选了才算",
        "· alt fire / charged / uncharged / semi-auto / auto\u3000switch to that fire mode's full panel, only calculated when chosen",
    ),
    "damage.help.arcane_name_rank": (
        "· 赋能 <名> [等级]\u3000如「赋能 主要·死首 5级」，省略按满级。内置估算计入已收录的常驻效果",
        "· arcane <name> [rank]\u3000e.g. arcane Primary Deadhead 5. Defaults to max rank",
    ),
    "damage.help.build_the_three_styles_can_be_mixed": (
        "◆ 配卡（三种写法可混用）",
        "◆ Build (the three styles can be mixed)",
    ),
    "damage.help.combon_heavy_attack_or_heavy_at_the_end_sta": (
        "· 连击N / 重击 / 架势名\u3000钢铁凤凰 / 猎鹰俯击 …：每段倍率+强制异常",
        "· comboN / heavy attack (or heavy at the end) / stance name\u3000each hit multiplier + forced status",
    ),
    "damage.help.corrosiven_strip": (
        "· 腐蚀N / 火剥甲\u3000腐蚀N：剥甲 26%+6%×每层，满层 −80%｜火剥甲：−50%",
        "· corrosiveN / strip\u3000corrosiveN: armor strip 26%+6% per stack, -80% at full stacks | strip: Heat armor strip -50%",
    ),
    "damage.help.dps": (
        "· DPS\u3000爆发/持续（均给含暴击与无暴击）",
        "· DPS\u3000burst / sustained (with and without crit)",
    ),
    "damage.help.elements": (
        "· 元素\u3000电 火 冰 毒（自动合成复合）｜冲击 穿刺 切割（只加同类型）",
        "· Elements\u3000electricity heat cold toxin (composites form automatically) | impact puncture slash (add to the same type only), e.g. electricity90",
    ),
    "damage.help.enemy_name": (
        "· 敌人名\u3000枪兵 / 重机枪手 / 轰击者 / 船员 / 恐鸟 / 夜灵 …（常用 19 个，支持模糊）；给了就用它的真实基准甲/血/盾，并估算击杀所需命中次数",
        "· Enemy name\u3000the enemy after vs (about 19 common enemies, fuzzy matching). Shows estimated hits to kill using the target's base armor, health, and shields.",
    ),
    "damage.help.english_18": (
        "· steelpath / lvN / bare number\u3000Steel Path | enemy level (a bare number is the level)",
        "· steelpath / lvN / bare number\u3000Steel Path | enemy level (a bare number is the level)",
    ),
    "damage.help.evolve_x": (
        "· 进化 基伤/暴击/爆头…\u3000灵化进化选项，可多次；改基础面板",
        "· evolve X\u3000Incarnon evolution choice, repeatable",
    ),
    "damage.help.examples": ("◆ 示例", "◆ Examples"),
    "damage.help.extra_15": (
        "· 急进猛突 / 创口溃烂 / 异况超量 / 一击必杀 / 奋力一掷\u3000按实际等级折算",
        "· Blood Rush / Weeping Wounds / Condition Overload / Killing Blow / Power Throw\u3000Scale with the actual mod rank",
    ),
    "damage.help.extra_20": (
        "· 异常N\u3000目标异常种类数",
        "· statusN\u3000Number of distinct status effects on the target",
    ),
    "damage.help.extra_21": (
        "· 镀层N / 满镀层\u3000镀层类击杀堆叠按 N 层计入，如镀层 分裂膛室",
        "· galvN / maxgalv\u3000Apply N or maximum on-kill stacks to equipped Galvanized mods, e.g. Galvanized Chamber",
    ),
    "damage.help.extra_22": (
        "· 超宏N\u3000内置估算可手填超宏池｜适应N\u3000Sentient 适应 1–4 层",
        "· overguardN / adaptationN\u3000Set the built-in estimate’s Overguard pool or 1–4 Sentient adaptation stacks",
    ),
    "damage.help.faction": (
        "· 派系\u3000G系 / C系 / I系 / 合一众 / 奥罗金 / 低语者 / 扎里曼 / 炽蛇军 / 科腐者 …",
        "· Faction\u3000grineer / corpus / infested / amalgam / orokin / sentient / narmer ...",
    ),
    "damage.help.fire_ns": (
        "· 开火N秒\u3000设置输出窗口，内置估算按窗口取平均火焰层数",
        "· fire Ns\u3000Set the combat window. Built-in estimates average Heat stacks over that window.",
    ),
    "damage.help.incarnon_base_form": (
        "· 灵化 / 基础形态\u3000默认按原型算；加「灵化」切灵化形态",
        "· incarnon / base form\u3000defaults to the base form; add incarnon to switch",
    ),
    "damage.help.kuva_radiation60": (
        "· 赤毒辐射60\u3000赤毒/信条/终幕回响加成 25-60%，元素要写",
        "· kuva-radiation60\u3000Kuva / Tenet / Coda bonus 25-60%, the element must be written",
    ),
    "damage.help.manual_bonuses": (
        "· 手写加成\u3000基伤 / 多重 / 暴率 / 暴伤 / 爆头倍率 / 派系（%）",
        "· Manual bonuses\u3000basedmgN / multishotN / critchanceN / critdmgN / hsmultN / factionN (%), e.g. critchance150",
    ),
    "damage.help.melee": (
        "· 近战\u3000伤害 空刃 对 重机枪手 100级 钢铁凤凰 异况超量 急进猛突 连击120",
        "· Melee\u3000damage Dark Dagger vs Heavy Gunner 100 combo120",
    ),
    "damage.help.melee_2": ("◆ 近战", "◆ Melee"),
    "damage.help.mod_names": (
        "· MOD 名\u3000满级值，可整条配卡直接粘贴：膛线 / 分裂膛室 / 镀层分裂膛室 / 地狱火 / 关键延迟 / 瞄准目标 …",
        "· MOD names\u3000max-rank values; a whole build can be pasted: Serration / Split Chamber / Hellfire / ...",
    ),
    "damage.help.other": ("◆ 其它", "◆ Other"),
    "damage.help.output": ("◆ 输出", "◆ Output"),
    "damage.help.overguardn": (
        "· 其它手写\u3000状态伤害N（只放大 DoT）｜基甲N（覆盖默认敌人基准甲）",
        "· statusdmgN / basearmorN\u3000Change damage over time or override the enemy’s base armor",
    ),
    "damage.help.rifle": (
        "· 步枪\u3000伤害 布拉玛 对 重机枪手 100级 膛线 分裂膛室 地狱火 电90",
        "· Rifle\u3000damage Bramma vs Heavy Gunner 100 Serration Split Chamber Hellfire electricity90",
    ),
    "damage.help.single_hit": (
        "· 单次命中\u3000对血/对盾（无暴击）→ 暴击与爆头期望（含暴击）",
        "· Single hit\u3000vs health / shield (no crit) → expected crit and headshot (with crit)",
    ),
    "damage.help.standalone_replay": (
        "· 独立复算\u3000距离N米 / 散布 / 关闭散布 / 剥甲N% / 元素剥甲N% / 连击档位N",
        "· Standalone replay\u3000distance=Nm / modelSpread=true / modelSpread=false / armourStrip=N% / elementalArmourStrip=N% / comboTier=N",
    ),
    "damage.help.status_effects": ("◆ 异常（U36 后元素差异的主要来源）", "◆ Status effects"),
    "damage.help.target_default": (
        "· 标准靶（默认） 170 级钢路凶魂百夫长 · 去超宏 · 无盾 · 躯干 · 30 秒",
        "· benchmark (default)  Lv170 Steel Path Thrax Centurion · No Overguard · No shields · Body · 30 s",
    ),
    "damage.help.target_overrides": (
        "· 预设后可加 有超宏 / 去超宏、有盾 / 无盾、普通（非钢路）",
        "· Override a preset with overguard / nooverguard, shield / noshield, or normal (non-Steel Path)",
    ),
    "damage.help.target_ranking": (
        "· 百夫长9999  9999 级钢路 · 带超宏 · 无盾 · 100% 爆头 · 瞄准 · 180 秒",
        "· sp9999  Lv9999 Steel Path · Overguard · No shields · 100% headshots · Aiming · 180 s",
    ),
    "damage.help.usage_damage_weapon_vs_enemy_faction_lvn_he": (
        "◆ 用法：伤害 <武器名> [对 敌人名] [派系] [N级] [爆头] [加成项…]",
        "◆ Usage: damage <weapon> [vs <enemy>] [faction] [lvN] [headshot] [modifiers...]",
    ),
    "damage.help.viraln_magneticn": (
        "· 病毒N / 磁力N\u30001-10 层，对血 / 对盾加伤",
        "· viralN / magneticN\u30001-10 stacks, extra damage to health / shields",
    ),
    "damage.mount_restriction.card_states_it_does_apply_to": (
        "{label}：卡面写明不适用于 {name}，效果未计入",
        "{label}: the card states it does not apply to {name}, effect not counted",
    ),
    "damage.mount_restriction.compatible_semi_auto_triggers_weapon_is": (
        "{label}：仅兼容半自动扳机（这把武器是 {value_2}），效果未计入",
        "{label}: only compatible with Semi-Auto triggers (this weapon is {value_2}), effect not counted",
    ),
    "damage.parse_args.arcane_found": ("未找到赋能「{nxt}」", 'Arcane "{nxt}" not found'),
    "damage.parse_args.stack_count_stated_in_source_counted": (
        "（层数原文未写，按 1 层）",
        " (stack count not stated in the source, counted as 1)",
    ),
    "damage.parse_args.stacks": ("（{n}/{cap} 层）", " ({n}/{cap} stacks)"),
    "damage.parse_args.too_many_arguments_first_words_parsed": (
        "参数过多：只解析前 {value_1} 个词，其余忽略",
        "Too many arguments: only the first {value_1} words are parsed, the rest are ignored",
    ),
    "damage.set_damage_duration.duration_is_clamped_to": (
        "输出时长按 {value_1}–{value_2} 秒取值：{duration} → {seconds}",
        "Duration is clamped to {value_1}–{value_2} s: {duration} → {seconds}",
    ),
    "engine.best_scan_replay.replay_capacity_differs_screenshot": (
        "回放容量与截图不一致",
        "Replay capacity differs from the screenshot",
    ),
    "engine.best_scan_replay.replay_differs_selected_evolutions": (
        "引擎回放与选定的进化不符",
        "The replay differs from the selected evolutions",
    ),
    "engine.catalog_equipment.engine_catalog_cannot_confirm_at_rank": (
        "引擎卡库无法确认{label}「{name}」及其等级",
        "The engine catalog cannot confirm {label} {name} at this rank",
    ),
    "engine.check.fingerprint_unavailable": ("服务未上报指纹", "Fingerprint unavailable"),
    "engine.combat_condition_lines.armor_strip": ("剥甲", "Armor strip"),
    "engine.combat_condition_lines.combo": ("连击 ×{value_1}", "Combo ×{value_1}"),
    "engine.combat_condition_lines.elemental_armor_strip": ("元素剥甲", "Elemental armor strip"),
    "engine.engine_url.use_valid_http_or_https_service": (
        "请填写有效的 HTTP 或 HTTPS 服务地址",
        "Use a valid HTTP or HTTPS service URL",
    ),
    "engine.ensure_healthy.cannot_start_managed_engine": (
        "本机独立引擎无法启动",
        "Cannot start the managed engine",
    ),
    "engine.ensure_healthy.engine_restart_pending_retry_shortly": (
        "引擎重启冷却中，请稍后重试",
        "Engine restart pending, retry shortly",
    ),
    "engine.ensure_healthy.managed_engine_failed_startup_check": (
        "本机独立引擎启动检查失败",
        "Managed engine failed its startup check",
    ),
    "engine.ensure_portable.engine_is_shutting_down": (
        "引擎正在关闭",
        "The engine is shutting down",
    ),
    "engine.ensure_portable.full_simulation_settings_have_changed": (
        "完整模拟设置已更新",
        "Full simulation settings have changed",
    ),
    "engine.fetch.engine_returned_different_evolution_route": (
        "引擎返回的进化与候选不符",
        "The engine returned a different evolution route",
    ),
    "engine.fetch.local_standalone_engine_data_version_does": (
        "本机独立引擎数据版本不匹配",
        "The local standalone engine data version does not match",
    ),
    "engine.fetch.panel_matching_is_temporarily_unavailable_specify": (
        "自动面板核对暂不可用，可手填已选模式和进化复算",
        "Panel matching is temporarily unavailable. Specify your mode and evolutions to recalculate.",
    ),
    "engine.fetch.panel_matching_timed_out_specify_your": (
        "面板核对超时，请手填进化后复算",
        "Panel matching timed out; specify your evolutions",
    ),
    "engine.fixed_inputs.fixed_replay_requires_confirmed_slots_ranks": (
        "固定复算需要完整确认槽位和卡片等级",
        "Fixed replay requires confirmed slots and ranks",
    ),
    "engine.fixed_inputs.mod_identity_or_rank_is_unconfirmed": (
        "有 MOD 的身份或等级无法确认",
        "A MOD identity or rank is unconfirmed",
    ),
    "engine.fixed_inputs.specify_either_combo_hits_or_combo": (
        "连击数和档位请选择一种",
        "Specify either combo hits or combo tier",
    ),
    "engine.fixed_inputs.specify_single_supported_stance": (
        "请填写一张引擎支持的架势",
        "Specify a single supported stance",
    ),
    "engine.fixed_inputs.these_items_or_fight_options_outside": (
        "这组装备或战斗条件暂未接入固定复算",
        "These items or fight options are outside fixed replay",
    ),
    "engine.fixed_inputs.use_at_most_one_exilus_mod": (
        "扩展槽最多一张 MOD",
        "Use at most one Exilus MOD",
    ),
    "engine.fixed_inputs.use_up_to_eight_distinct_regular": (
        "普通槽位最多八张且 MOD 不得重复",
        "Use up to eight distinct regular MODs",
    ),
    "engine.fixed_reply.attacks": ("· 攻击 {shots} 次", "· {shots} attacks"),
    "engine.fixed_reply.average_dps_over": (
        "◆ {secs} 秒平均 DPS\u3000{value_2}",
        "◆ Average DPS over {secs} s\u3000{value_2}",
    ),
    "engine.fixed_reply.capacity_default_polarities": (
        "· 默认极性容量 {cap}/{limit}",
        "· Capacity with default polarities {cap}/{limit}",
    ),
    "engine.fixed_reply.mode_evolutions_matched_to_screenshot_panel": (
        "· 射击模式与进化按截图面板核对",
        "· Mode and evolutions matched to the screenshot panel",
    ),
    "engine.fixed_reply.mode_or_evolutions_specified_in_command": (
        "· 射击模式或进化按指令设定",
        "· Mode or evolutions specified in the command",
    ),
    "engine.fixed_reply.neutral_attack": ("平砍", "Neutral attack"),
    "engine.fixed_reply.over_capacity_default_polarities_confirm_your": (
        "※ 默认极性下超容量，实际装配需核对",
        "※ Over capacity with default polarities. Confirm your installed slots.",
    ),
    "engine.fixed_reply.rank": ("· {name} · 等级 {rank}", "· {name} · Rank {rank}"),
    "engine.fixed_reply.rank_2": ("· {label} {name} · {rank} 级", "· {label} {name} · Rank {rank}"),
    "engine.fixed_reply.same_panel_evolutions_selected_by_highest": (
        "· 面板无法区分的进化按当前目标选最高窗口 DPS · {codes}",
        "· Same-panel evolutions selected by highest window DPS on this target · {codes}",
    ),
    "engine.fixed_reply.screenshot_capacity": (
        "· 截图容量 {value_1}/{value_2}",
        "· Screenshot capacity {value_1}/{value_2}",
    ),
    "engine.fixed_reply.shots_reloads": (
        "· 开火 {shots} 次 · 装填 {reloads} 次",
        "· {shots} shots · {reloads} reloads",
    ),
    "engine.fixed_reply.some_effects_were_excluded_damage_estimate": (
        "※ 部分效果未计入伤害",
        "※ Some effects were excluded from the damage estimate",
    ),
    "engine.fixed_reply.standalone_engine": ("· 独立引擎", "· Standalone engine"),
    "engine.fixed_reply.weak_points": ("弱点 {chance}", "Weak points {chance}"),
    "engine.mod_identity.invalid_mod_rank_in_replay": (
        "MOD 回放等级无效",
        "Invalid Mod rank in replay",
    ),
    "engine.notify.simulation": ("完整模拟", "Simulation"),
    "engine.portable_damage_request.combat_window": ("窗口时长", "Combat window"),
    "engine.portable_damage_request.conflicting_combat_options": (
        "战斗条件重复且不一致",
        "Conflicting combat options",
    ),
    "engine.portable_damage_request.enemy_level": ("敌人等级", "Enemy level"),
    "engine.portable_damage_request.invalid_fire_mode_index": (
        "射击模式索引有误",
        "Invalid fire mode index",
    ),
    "engine.portable_fixed_lines.could_estimate_loadout_damage_try_again": (
        "本次未能算出配装伤害，请重试",
        "Could not estimate loadout damage. Try again.",
    ),
    "engine.portable_fixed_lines.incarnon_choices_unconfirmed_in_scan": (
        "截图的进化选择未确认",
        "Incarnon choices are unconfirmed in the scan",
    ),
    "engine.portable_fixed_lines.selected_attack_mode_is_unavailable_or": (
        "所选攻击模式不可用或不唯一",
        "The selected attack mode is unavailable or ambiguous",
    ),
    "engine.portable_fixed_lines.weapon_or_enemy_cannot_be_matched": (
        "该武器或敌人暂无法精确匹配",
        "This weapon or enemy cannot be matched exactly",
    ),
    "engine.portable_health.local_standalone_engine_version_does_match": (
        "本机独立引擎版本不匹配",
        "The local standalone engine version does not match",
    ),
    "engine.portable_request.check_standalone_engine_port": (
        "请核对独立引擎端口",
        "Check the standalone engine port",
    ),
    "engine.portable_request.loadout_could_be_calculated": (
        "暂时无法计算这组配装",
        "This loadout could not be calculated",
    ),
    "engine.portable_request.request_timed_out_first_calculation_can": (
        "请求超时。首次计算较慢，结果可能仍在缓存中，请稍后重试。",
        "Request timed out. The first calculation can take longer. Try again shortly for a cached result.",
    ),
    "engine.portable_target_enemy.enemy_cannot_be_matched_exactly": (
        "该敌人暂无法精确匹配",
        "This enemy cannot be matched exactly",
    ),
    "engine.reject_custom_defense.base_armor": ("基准护甲", "Base armor"),
    "engine.reject_custom_defense.overguard_cannot_be_overridden_in_portable": (
        "超宏防护 暂不支持手动覆盖，可用「有超宏」按敌人原生数值缩放",
        'Overguard cannot be overridden in portable replay. Use "overguard" to scale the native pool.',
    ),
    "engine.request.simulation_rejected_build": (
        "完整模拟拒绝配装",
        "Simulation rejected the build",
    ),
    "engine.request.simulation_rejected_build_tc": (
        "完整模拟拒绝配装，请确认武器、MOD 等级或配装条件是否受支持",
        "Simulation rejected the build. Check whether the weapon, mod ranks, or build options are supported.",
    ),
    "engine.request.simulation_service_rejected_token": (
        "完整模拟令牌未通过验证",
        "Simulation service rejected the token",
    ),
    "engine.request.simulation_service_unavailable": (
        "完整模拟服务暂时不可用",
        "Simulation service unavailable",
    ),
    "engine.request.simulation_service_unreachable_or_returned_invalid": (
        "完整模拟服务无法连接或响应无效",
        "Simulation service unreachable or returned invalid data",
    ),
    "engine.request.update_connected_engine_to_enable_build": (
        "请更新所连引擎以启用配卡搜索",
        "Update the connected engine to enable build search",
    ),
    "engine.resolve_scan_context.selected_fire_mode_is_unavailable": (
        "所选射击模式不可用",
        "The selected fire mode is unavailable",
    ),
    "engine.resolve_scan_context.specify_your_evolutions_to_narrow_candidate": (
        "进化候选较多，请直接填写已选进化",
        "Specify your evolutions to narrow the candidate set",
    ),
    "engine.scan_context_candidates.evolution_code_is_invalid_or_repeated": (
        "进化编号无效或同一阶重复，格式如「进化 2-2」",
        'The evolution code is invalid or repeated for a tier. Use a code such as "evolve 2-2".',
    ),
    "engine.scan_context_message.panel_matches_other_choices_need_confirmation": (
        "面板可确认 {value_1}，其余选项待核对",
        "Panel matches {value_1}; other choices need confirmation",
    ),
    "engine.scan_context_message.panel_stats_disagree_engine_candidates": (
        "面板与引擎候选对不上，射击模式或进化待核对",
        "Panel stats disagree with the engine candidates",
    ),
    "engine.scan_context_message.several_modes_or_evolution_routes_match": (
        "多套射击模式或进化的面板相同",
        "Several modes or evolution routes match the panel",
    ),
    "engine.scan_context_message.specify_base_form_alt_fire_or": (
        "。可加「基础形态」「副开火」或「灵化」确认模式",
        '. Specify "base form", "alt fire" or "incarnon" to confirm the mode',
    ),
    "engine.scan_context_message.too_few_usable_panel_stats_to": (
        "面板可用数值不足，暂不能反推射击模式或进化",
        "Too few usable panel stats to infer the mode or evolutions",
    ),
    "engine.scan_context_message.verifying_your_choices_use_scandamage": (
        "。确认实际路线后可用「识卡伤害{mode} {example}」",
        '. After verifying your choices, use "scandamage{mode} {example}"',
    ),
    "engine.scan_mode_label.alternate_fire": ("次要射击", "Alternate fire"),
    "engine.scan_mode_label.mode": ("模式 {value_1}", "Mode {value_1}"),
    "engine.scan_mode_label.primary_fire": ("主射", "Primary fire"),
    "engine.scan_replay_equipment.engine_catalog_could_confirm_at_rank": (
        "引擎卡库无法确认「{name}」及其等级",
        "The engine catalog could not confirm {name} at this rank",
    ),
    "engine.scan_replay_equipment.exilus_or_arcane_rank_needs_confirmation": (
        "扩展槽或赋能等级待核对",
        "Exilus or Arcane rank needs confirmation",
    ),
    "engine.scan_slot_polarity.screenshot_capacity_disagrees_engine_catalog": (
        "截图容量与引擎卡库不符",
        "Screenshot capacity disagrees with the engine catalog",
    ),
    "engine.search_request.build_search_timed_out": ("配卡搜索超时", "Build search timed out"),
    "engine.search_request.engine_rejected_search_input": (
        "完整引擎拒绝搜索输入",
        "Engine rejected the search input",
    ),
    "engine.search_request.managed_build_search_is_unavailable": (
        "本机引擎搜索服务不可用",
        "Managed build search is unavailable",
    ),
    "engine.simulation_lines.default_attack": ("默认攻击", "default attack"),
    "engine.simulation_lines.engine_models_melee_exposure_at_four": (
        "※ 此版引擎按四层常驻计算近战·暴露",
        "※ This engine models Melee Exposure at four permanent stacks.",
    ),
    "engine.simulation_lines.heavy_attack": ("重击", "heavy attack"),
    "engine.simulation_lines.lv": (
        "· 目标 {target} {level} 级 · {difficulty} · {shot} · {defense}",
        "· {target} Lv {level} · {difficulty} · {shot} · {defense}",
    ),
    "engine.simulation_lines.rank": ("· {shown} {rank} 级", "· {shown} rank {rank}"),
    "engine.simulation_lines.rank_is_unknown_confirmed_equipment": (
        "※ {raw}等级未知，本次仅模拟已确认配装",
        "※ {raw} rank is unknown. Confirmed equipment only.",
    ),
    "engine.simulation_lines.runs_mean_dps_mean_kills": (
        "· {duration} 秒 × {runs} 轮｜平均 DPS {dps}｜平均击杀 {kills}",
        "· {duration}s × {runs} runs | mean DPS {dps} | mean kills {kills}",
    ),
    "engine.simulation_lines.screenshot_stats_differ_simulation_uses_confirmed": (
        "※ 原图面板还有差值，模拟使用已确认槽位和引擎基础数据",
        "※ Screenshot stats differ. Simulation uses the confirmed slots and engine base stats.",
    ),
    "engine.simulation_lines.simulation": ("◆ {name}｜完整模拟", "◆ {name} | Simulation"),
    "engine.simulation_lines.simulation_returned_incomplete_damage_data": (
        "◆ 完整模拟回执缺少伤害数据",
        "◆ Simulation returned incomplete damage data",
    ),
    "engine.simulation_lines.simulation_unavailable": (
        "◆ 完整模拟不可用",
        "◆ Simulation unavailable",
    ),
    "engine.simulation_request.aiming_requires_portable_engine": (
        "瞄准工况需使用便携引擎",
        "Aiming requires the portable engine",
    ),
    "engine.simulation_request.simulation_requires_confirmed_valence_element_value": (
        "完整模拟需要已确认的效价种类和数值",
        "Simulation requires a confirmed valence element and value",
    ),
    "engine.simulation_request.specify_valence_element": (
        "效价元素未指定",
        "Specify the valence element",
    ),
    "engine.simulation_request.unconfirmed_arcane_rank": (
        "赋能等级未确认",
        "Unconfirmed Arcane rank",
    ),
    "engine.target.test_target_base_health": (
        "{faction} 合成靶（基准血量 700）",
        "{faction} test target (700 base health)",
    ),
    "engine.unsupported.these_manual_bonuses_or_fight_options": (
        "这组手填增益或战斗条件暂未接入完整模拟，可切回内置估算",
        "These manual bonuses or fight options are unavailable in Simulation. Use Built-in Estimate.",
    ),
    "engine.validate_benchmark_target.invalid_benchmark_target": (
        "靶标参数有误",
        "Invalid benchmark target",
    ),
    "engine.validate_fixed_replay.arcanes_do_match_build": (
        "赋能回放与配装不符",
        "Arcanes do not match the build",
    ),
    "engine.validate_fixed_replay.could_estimate_damage_selected_build_enemy": (
        "暂时无法按所选的配装和敌人计算伤害",
        "Could not estimate damage with the selected build and enemy",
    ),
    "engine.validate_fixed_replay.dps_unavailable_attack_in_standalone_engine": (
        "独立引擎暂未算出此攻击的 DPS",
        "DPS unavailable for this attack in the standalone engine",
    ),
    "engine.validate_fixed_replay.evolutions_do_match_build": (
        "进化回放与配装不符",
        "Evolutions do not match the build",
    ),
    "engine.validate_fixed_replay.exilus_slot_does_match_build": (
        "扩展槽回放与配装不符",
        "Exilus slot does not match the build",
    ),
    "engine.validate_fixed_replay.stance_does_match_build": (
        "架势回放与配装不符",
        "The stance does not match the build",
    ),
    "engine.validate_fixed_replay.standalone_engine_did_confirm_shields_or": (
        "独立引擎未确认目标护盾或超宏设置",
        "The standalone engine did not confirm shields or Overguard",
    ),
    "engine.validate_fixed_replay.standalone_engine_did_confirm_spread_modeling": (
        "当前独立引擎未确认散布计算",
        "The standalone engine did not confirm spread modeling",
    ),
    "engine.validate_fixed_replay.standalone_replay_different_combat_options": (
        "独立引擎回放的战斗条件不符",
        "Standalone replay used different combat options",
    ),
    "engine.validate_portable_context.armor_strip_fraction": ("剥甲比例", "Armor strip fraction"),
    "engine.validate_portable_context.cloaking": ("隐匿", "Cloaking"),
    "engine.validate_portable_context.combat_state_must_be_an_object": (
        "战斗状态格式有误",
        "Combat state must be an object",
    ),
    "engine.validate_portable_context.combo_tier": ("连击档位", "Combo tier"),
    "engine.validate_portable_context.detonation_batch_size_must_be_an": (
        "引爆批量须为 1–8 的整数",
        "Detonation batch size must be an integer from 1 to 8",
    ),
    "engine.validate_portable_context.detonation_delay": ("引爆延迟", "Detonation delay"),
    "engine.validate_portable_context.distance": ("距离", "Distance"),
    "engine.validate_portable_context.elemental_armor_strip_fraction": (
        "元素剥甲比例",
        "Elemental armor strip fraction",
    ),
    "engine.validate_portable_context.innate_element_value": (
        "固有元素数值",
        "Innate element value",
    ),
    "engine.validate_portable_context.invalid_exilus_equipment_or_rank": (
        "扩展槽装备或等级有误",
        "Invalid Exilus equipment or rank",
    ),
    "engine.validate_portable_context.invalid_trigger_policy": (
        "触发策略有误",
        "Invalid trigger policy",
    ),
    "engine.validate_portable_context.meters": ("米", "meters"),
    "engine.validate_portable_context.nearest_enemy_distance": (
        "最近敌人距离",
        "Nearest enemy distance",
    ),
    "engine.validate_portable_context.seconds": ("秒", "seconds"),
    "engine.validate_portable_context.spread_modeling": ("散布", "Spread modeling"),
    "engine.validate_portable_context.unknown_or_malformed_combat_options": (
        "战斗条件含有未知选项或格式有误",
        "Unknown or malformed combat options",
    ),
    "engine.validate_portable_context.weak_point_charge": ("攒条全弱点", "Weak-point charge"),
    "engine.validate_portable_context.weak_point_hit_chance": (
        "弱点命中率",
        "Weak-point hit chance",
    ),
    "engine.version.unexpected_service_or_missing_engine_version": (
        "服务身份或版本回执不匹配",
        "Unexpected service or missing engine version",
    ),
    "engine.weakpoint_target_option.weak_point_chance_must_be": (
        "弱点命中率须在 0–100% 之间",
        "Weak-point chance must be 0–100%",
    ),
    "engine.weapon_panel_lines.critical_chance_critical_multiplier": (
        "· {label} {damage} · 暴击几率 {crit} · 暴击倍率 ×{multiplier}",
        "· {label} {damage} · Critical chance {crit} · Critical multiplier ×{multiplier}",
    ),
    "engine.weapon_panel_lines.explosion_damage_per_hit": (
        "范围爆炸伤害（单次命中）",
        "Explosion damage per hit",
    ),
    "engine.weapon_panel_lines.multishot": (" · 多重射击 {multishot}", " · Multishot {multishot}"),
    "engine.weapon_panel_lines.status_chance": (
        "· 触发几率 {status} · {rate_text}",
        "· Status chance {status} · {rate_text}",
    ),
    "engine.weapon_panel_lines.value": ("{rate_label} {rate}/秒", "{rate_label} {rate}/s"),
    "engine.with_portable_options.engine_options_must_be_an_object": (
        "引擎可选参数须为对象",
        "Engine options must be an object",
    ),
    "engine.with_portable_options.invalid_arcane_equipment_rank_or_stacks": (
        "赋能装备、等级或层数有误",
        "Invalid Arcane equipment, rank, or stacks",
    ),
    "scan.card_lines.all_comparable_items_match": ("可比项目吻合", "all comparable items match"),
    "scan.card_lines.arcane_conditional_bonuses_counted": (
        "· 赋能：{name}（{level}，条件加成未计入）",
        "· Arcane: {name} ({level}, conditional bonuses not counted)",
    ),
    "scan.card_lines.base_derived_same_screenshot_panel_match": (
        "· 基础由同一截图面板反推，数值吻合仅证自洽，不是独立识别验证",
        "· Base was derived from the same screenshot panel; a match only shows self-consistency, not independent verification",
    ),
    "scan.card_lines.base_total_crit_status": (
        "· 基础\u3000{parts}（计 {value_2}）｜暴击 {cc}%×{cm}｜触发 {sc}%",
        "· Base\u3000{parts} (total {value_2})｜Crit {cc}% x{cm}｜Status {sc}%",
    ),
    "scan.card_lines.built_in_estimate_grineer_lv_body": (
        "※ 内置估算 · {faction} 100 级 · 躯干。每行只拆这一张，比较已计入的效果。— 表示暂无法估算。",
        "※ Built-in estimate · {faction} Lv100 · Body. Each row removes only that mod. Only modeled effects are counted. — means unavailable.",
    ),
    "scan.card_lines.built_in_estimate_target": (
        "※ 内置估算 · {target} · 躯干。每行只拆这一张，比较已计入的效果。— 表示暂无法估算。",
        "※ Built-in estimate · {target} · Body. Each row removes only that mod. Only modeled effects are counted. — means unavailable.",
    ),
    "scan.card_lines.capacity": ("｜容量 {capacity}", "｜Capacity {capacity}"),
    "scan.card_lines.card_may_have_been_missed_or": (
        "※ ⚠ 可能漏读了卡片，或某张卡的等级推断有误",
        "※ ⚠ A card may have been missed, or a card's rank may be inferred wrongly",
    ),
    "scan.card_lines.cards_undetermined_rank_bonuses_calculated": (
        "※ ⚠ 等级无法确定的卡：{value_1}（未折算加成）",
        "※ ⚠ Cards with undetermined rank: {value_1} (bonuses not calculated)",
    ),
    "scan.card_lines.combined_elements": (
        "◆ 合成后元素：{value_1}",
        "◆ Combined Elements: {value_1}",
    ),
    "scan.card_lines.confirmed_mod_bonuses": (
        "◆ 按已确认等级折算的加成：{value_1}",
        "◆ Confirmed MOD bonuses: {value_1}",
    ),
    "scan.card_lines.dps_without": ("\u3000拆下后 DPS / 变化", "\u3000DPS without / %"),
    "scan.card_lines.exilus": ("扩展", "Exilus"),
    "scan.card_lines.extra_critical_chance_on_heavy_attacks": (
        "重击时暴击率再+{crit_chance_heavy}%",
        "+{crit_chance_heavy}% extra Critical Chance on heavy attacks",
    ),
    "scan.card_lines.full_build_burst_dps": ("整套爆发 DPS", "Full-build burst DPS"),
    "scan.card_lines.full_build_practical_dps": ("整套实战 DPS", "Full-build practical DPS"),
    "scan.card_lines.full_build_sustained_dps": ("整套持续 DPS", "Full-build sustained DPS"),
    "scan.card_lines.heavy_attack_hit_combo_crit": (
        "\u3000重击（{combo_hits} 连击{extra}）：{health}｜含暴击 {health_crit}",
        "\u3000Heavy attack ({combo_hits}-hit combo{extra}): {health}｜with crit {health_crit}",
    ),
    "scan.card_lines.in_database_ignored": (
        "· {value_1}\u3000\u3000⚠ 库中未收录，已忽略",
        "· {value_1}\u3000\u3000⚠ Not in database, ignored",
    ),
    "scan.card_lines.installed": ("已装", "Installed"),
    "scan.card_lines.item_scanned_calculated_result": (
        "\u3000项目\u3000识别值\u3000本地推算\u3000结果",
        "\u3000Item\u3000Scanned\u3000Calculated\u3000Result",
    ),
    "scan.card_lines.locked": ("已锁", "Locked"),
    "scan.card_lines.match": ("吻合", "Match"),
    "scan.card_lines.mismatch": ("⚠ 对不上", "⚠ Mismatch"),
    "scan.card_lines.mismatched": ("{value_1} 项对不上", "{value_1} mismatched"),
    "scan.card_lines.mod_capacity_rank_effect": (
        "\u3000卡片\u3000容量与等级\u3000效果",
        "\u3000Mod\u3000Capacity & Rank\u3000Effect",
    ),
    "scan.card_lines.mod_ranks_checked_against_upgrade_pips": (
        "※ 等级按截图中的强化刻度与容量核对。",
        "※ MOD ranks are checked against the upgrade pips and drain shown in the screenshot.",
    ),
    "scan.card_lines.mods": ("◆ 卡片（{value_1} 张）", "◆ Mods ({value_1})"),
    "scan.card_lines.more_separate_segments_use_damage_command": (
        "\u3000另有 {value_1} 段独立判定：{top3}…（用「伤害」指令可看每段明细）",
        '\u3000{value_1} more separate segments: {top3}… (use the "damage" command for per-segment details)',
    ),
    "scan.card_lines.names_in_database": (
        "※ 库中未收录的名称：{value_1}",
        "※ Names not in database: {value_1}",
    ),
    "scan.card_lines.panel": ("· 面板\u3000{panel_base}", "· Panel\u3000{panel_base}"),
    "scan.card_lines.panel_check": ("面板校验", "Panel check"),
    "scan.card_lines.panel_check_compares_usable_values_it": (
        "· 面板校验仅比较可用数值，不代表图像识别完整无误",
        "· The panel check only compares usable values; it does not prove the scan is complete and correct",
    ),
    "scan.card_lines.per_hit": ("单次命中", "per hit"),
    "scan.card_lines.per_shot": ("单发", "per shot"),
    "scan.card_lines.rank_unconfirmed": ("等级待核对", "Rank unconfirmed"),
    "scan.card_lines.rank_unconfirmed_2": ("等级未确认", "rank unconfirmed"),
    "scan.card_lines.rank_unconfirmed_values_calculated": (
        "⚠ 等级未确认，未折算",
        "⚠ Rank unconfirmed, values not calculated",
    ),
    "scan.card_lines.reference_lv_body_no_armor_strip": (
        "◆ 参考（{fac_zh} {level}级·身体，无剥甲/异常层数）：{hit} {health}｜暴击期望 ×{crit_exp} → {value_6}",
        "◆ Reference: {fac_zh} Lv {level}, body (no armor strip or status stacks)｜{hit} {health} ×{crit_exp} crit expectation → {value_6}",
    ),
    "scan.card_lines.riven_mod_random_stats_values_cannot": (
        "· {value_1}\u3000\u3000裂罅紫卡（词缀随机，数值无法核算）{value_2}",
        "· {value_1}\u3000\u3000Riven Mod (random stats, values cannot be calculated){value_2}",
    ),
    "scan.card_lines.row_slot": ("{number}{column}", "Row {number}, slot {column}"),
    "scan.card_lines.scan_mods": (
        "◆ 识别：{n_mods} 张卡{cap}{verdict}",
        "◆ Scan: {n_mods} mods{cap}{verdict}",
    ),
    "scan.card_lines.scan_status_result_unconfirmed_no_scan": (
        "◆ 识卡状态：结果未确认，本次不生成识卡伤害记录",
        "◆ Scan Status: result unconfirmed; no scan damage record is generated this time",
    ),
    "scan.card_lines.scan_status_slots_confirmed_screenshot_stats": (
        "◆ 识卡状态：已确认槽位，原图面板或赋能等级待核对",
        "◆ Scan status: slots confirmed; screenshot stats or Arcane rank still need review",
    ),
    "scan.card_lines.scanned_vs_local_calculation": (
        "◆ {check_label}（识别值 vs 本地推算）",
        "◆ {check_label} (scanned vs local calculation)",
    ),
    "scan.card_lines.self_consistency_check": ("反推自洽", "Self-consistency check"),
    "scan.card_lines.similar_weapons": ("※ 近似武器：{value_1}", "※ Similar weapons: {value_1}"),
    "scan.card_lines.slot_verification": ("◆ 逐槽核对", "◆ Slot verification"),
    "scan.card_lines.these_cards_have_no_values_or": (
        "※ 以下卡无数值或暂不支持，未计入：{value_1}",
        "※ These cards have no values or are unsupported, not counted: {value_1}",
    ),
    "scan.card_lines.throw_consecutive_stacks_crit": (
        "\u3000投掷（连续 {stacks}/{max_stacks} 层，×{mult}）：{health}｜含暴击 {health_crit}",
        "\u3000Throw ({stacks}/{max_stacks} consecutive stacks, x{mult}): {health}｜with crit {health_crit}",
    ),
    "scan.card_lines.throw_damage_per_stack": (
        "投掷伤害+{throw_dmg}%/层{value_2}",
        "Throw Damage +{throw_dmg}% per stack{value_2}",
    ),
    "scan.card_lines.to_verify": ("· 待核对：{msg}", "· To verify: {msg}"),
    "scan.card_lines.unconfirmed": ("待核对", "Unconfirmed"),
    "scan.card_lines.value": ("{label}{value_2}", "{label} {value_2}"),
    "scan.card_lines.value_2": ("{label}{value_2}%", "{label} {value_2}%"),
    "scan.card_lines.value_3": ("{value_1}{val}%", "{value_1} {val}%"),
    "scan.card_lines.value_4": ("{name}{total}", "{name} {total}"),
    "scan.card_lines.values_converted": ("数值未折算", "values not converted"),
    "scan.card_lines.weapon_evolutions_or_buffs_outside_screenshot": (
        "※ ⚠ 武器进化或截图外的增益可能影响面板",
        "※ ⚠ Weapon evolutions or buffs outside the screenshot may affect the panel",
    ),
    "scan.card_lines.weapon_name_matched_by_substring_please": (
        "· 武器名称经代码子串匹配：「{value_1}」→「{wz}」，请核对原图",
        '· Weapon name matched by substring: "{value_1}" → "{wz}", please check the original image',
    ),
    "scan.card_lines.weapon_panel": ("◆ 武器面板", "◆ Weapon Panel"),
    "scan.card_lines.weapon_recognized_read_as": (
        "◆ 武器：未能识别（读到的是「{value_1}」）",
        '◆ Weapon: not recognized (read as "{value_1}")',
    ),
    "scan.experimental": (
        "※ 识卡为实验功能，默认关闭。识别可能较慢或不完整。",
        "※ Build Scan is experimental and off by default. Scans may be slow or incomplete.",
    ),
    "scan.finish_scan.build_scan_damage_details": (
        "配卡识别 · 伤害详情",
        "Build Scan · Damage Details",
    ),
    "scan.finish_scan.damage_details": ("伤害详情", "Damage details"),
    "scan.finish_scan.damage_details_send_usable_by_you": (
        "※ 伤害详情：发送「{command}」；30 分钟内仅本人在当前会话可用",
        '※ Damage details: send "{command}"; usable by you only, in this chat, within 30 minutes',
    ),
    "scan.finish_scan.damage_details_tap_button_below_or": (
        "※ 伤害详情：点下方按钮，或发送「{command}」；30 分钟内仅本人可用",
        '※ Damage details: tap the button below or send "{command}"; usable by you only, within 30 minutes',
    ),
    "scan.finish_scan.no_chat_or_user_id_available": (
        "※ 未取得会话或用户标识，无法保存复算记录；可用「伤害 武器名」手动配卡计算",
        '※ No chat or user id available, so the recalculation record cannot be saved; use "damage <weapon>" to calculate a build by hand',
    ),
    "scan.finish_scan.raw_scan_result": ("\u3000原始识别结果：", "\u3000Raw scan result: "),
    "scan.finish_scan.recalculate_vs_another_target": (
        "换目标复算",
        "Recalculate vs another target",
    ),
    "scan.finish_scan.recalculate_vs_another_target_vs_heavy": (
        "· 换目标复算：{command} 对 重机枪手 150级 爆头",
        "· Recalculate vs another target: {command} vs Heavy Gunner 150 headshot",
    ),
    "scan.finish_scan.scandamage": ("识卡伤害 #{token}", "scandamage #{token}"),
    "scan.finish_scan.vs": (" 对 ", " vs "),
    "scan.h_scan.build_scan": ("配卡识别", "Build Scan"),
    "scan.h_scan.build_scan_2": ("识卡", "Build scan"),
    "scan.h_scan.build_scan_3": ("识卡", "Build Scan"),
    "scan.h_scan.build_scan_timed_out_please_retry": (
        "识卡超时，请稍后重试",
        "Build scan timed out. Please retry.",
    ),
    "scan.h_scan.channel_timed_out_returned_empty_no": (
        "① 渠道超时/返回空；② 未配视觉模型",
        "(1) channel timed out / returned empty; (2) no vision model configured",
    ),
    "scan.h_scan.chat_already_build_being_scanned_or": (
        "⏳ 本会话的上一张配卡还在识别或排队，请等结果出来后再发",
        "⏳ This chat already has a build being scanned or queued. Wait for its result.",
    ),
    "scan.h_scan.details": ("◆ 说明", "◆ Details"),
    "scan.h_scan.possible_causes": ("可能原因", "Possible causes"),
    "scan.h_scan.rank_count_lit_pips_on_same": (
        "· 定级\u3000数同槽亮刻度，用右上容量数字及颜色核对",
        "· Rank\u3000count the lit pips on the same card and cross-check its capacity number and color",
    ),
    "scan.h_scan.reads_weapon_rank_every_mod_card": (
        "· 读出\u3000武器（含等级）＋每张 MOD 卡与其实际等级＋面板数值",
        "· Reads\u3000the weapon (with rank) + every MOD card with its actual rank + panel values",
    ),
    "scan.h_scan.recalculate_change_enemy_level_headshot_scandamage": (
        "· 复算\u3000想换敌人/等级/爆头：识卡伤害 对 重机枪手 150级 爆头",
        "· Recalculate\u3000change enemy / level / headshot: scandamage vs Heavy Gunner 150 headshot",
    ),
    "scan.h_scan.regular_mods_consume_capacity_green_halves": (
        "· 普通槽扣容量\u3000绿减半向上取整／红多扣约25%／白或卡面本色原价",
        "· Regular mods consume capacity\u3000green halves it, rounded up; red adds about 25%; the neutral color uses the base cost",
    ),
    "scan.h_scan.requirement_multimodal_model_must_be_configured": (
        "· 前置\u3000需要 AstrBot 里配好一个多模态模型（如 Qwen3-VL / glm-4.1v）",
        "· Requirement\u3000a multimodal model must be configured in AstrBot (e.g. Qwen3-VL / glm-4.1v)",
    ),
    "scan.h_scan.resend_once_if_it_still_fails": (
        "先重发一次；仍失败请联系机器人管理员查看日志里的「配卡识别」条目（会写明是哪个渠道、什么原因）",
        'Resend once; if it still fails, ask the bot admin to check the "配卡识别" entries in the log (they name the channel and the reason)',
    ),
    "scan.h_scan.scan_failed_vision_channel_returned_nothing": (
        "截图识别失败：视觉渠道没给出可解析结果",
        "Scan failed: the vision channel returned nothing parseable",
    ),
    "scan.h_scan.stances_auras_supply_capacity_green_doubles": (
        "· 架势和光环加容量\u3000绿加倍／红约为原值的80%／白或卡面本色原值",
        "· Stances and auras supply capacity\u3000green doubles it; red supplies about 80%; the neutral color uses the base value",
    ),
    "scan.h_scan.usage_send_screenshot_of_weapon_upgrade": (
        "◆ 用法：发一张武器「升级」界面截图，配上文字「识卡」",
        '◆ Usage: send a screenshot of the weapon "Upgrade" screen with the text "scan"',
    ),
    "scan.h_scan.verification_cross_checked_against_panel_values": (
        "· 校验\u3000再用面板数值交叉校验；伤害详情可用「识卡伤害」查看（同「伤害计算」公式）",
        '· Verification\u3000cross-checked against the panel values; details via "scandamage" (same formula as "damage")',
    ),
    "scan.h_scan_damage.build_scan_damage": ("识卡伤害", "Build Scan Damage"),
    "scan.h_scan_damage.cannot_confirm_chat_or_sender_so": (
        "无法确认当前会话或发送者，不能读取识卡记录",
        "Cannot confirm the chat or sender, so the scan record cannot be read",
    ),
    "scan.h_scan_damage.default_target": ("默认目标", "Default target"),
    "scan.h_scan_damage.evolve": (" 进化 {code}", " evolve {code}"),
    "scan.h_scan_damage.example_scandamage_corpus_scandamage_combo": (
        "· 示例\u3000识卡伤害 C系 120级｜识卡伤害 满镀层 异常4 连击120 重击",
        "· Example\u3000scandamage corpus 120 | scandamage combo120",
    ),
    "scan.h_scan_damage.example_scandamage_vs_heavy_gunner_headshot": (
        "· 示例\u3000识卡伤害 对 重机枪手 150级 爆头",
        "· Example\u3000scandamage vs Heavy Gunner 150 headshot",
    ),
    "scan.h_scan_damage.how_to_fix_send_scan_again": (
        "※ ⚠ 怎么改：重新发一次「识卡」后再试；参数写法见「伤害」指令的用法页",
        '※ ⚠ How to fix: send "scan" again and retry; for the argument syntax see the "damage" usage page',
    ),
    "scan.h_scan_damage.how_to_fix_send_scan_first": (
        "※ ⚠ 怎么改：先发一次「识卡」；参数写法与「伤害」指令一致（识卡伤害 = 伤害 + 已识别配卡）",
        '※ ⚠ How to fix: send "scan" first; arguments are written like the "damage" command (scandamage = damage + the scanned build)',
    ),
    "scan.h_scan_damage.reason_recalculation_error_internal_error_details": (
        "◆ 原因：复算出错（内部错误，详情已写入日志）",
        "◆ Reason: recalculation error (internal error, details are in the log)",
    ),
    "scan.h_scan_damage.scan_record_does_exist_expired_or": (
        "该识卡记录不存在、已过期，或不属于当前会话与发送者",
        "That scan record does not exist, has expired, or does not belong to this chat and sender",
    ),
    "scan.h_scan_damage.scandamage": ("识卡伤害", "scandamage"),
    "scan.h_scan_damage.usage_first_send_scan_weapon_upgrade": (
        "◆ 用法：先发「识卡 + 武器升级界面截图」，再用本指令复算",
        '◆ Usage: first send "scan" + a weapon Upgrade screenshot, then use this command to recalculate',
    ),
    "scan.h_scan_damage.you_have_no_scan_record_in": (
        "当前会话中，你在 30 分钟内没有识卡记录",
        "You have no scan record in this chat within the last 30 minutes",
    ),
    "scan.loadout_detail_lines.to_change_target_try_scandamage_vs": (
        "※ 要换目标，可发「识卡伤害 对 重机枪手 150级 爆头」。",
        '※ To change the target, try "scandamage vs Heavy Gunner 150 headshot".',
    ),
    "scan.notify.build_scan": ("配卡识别", "Build scan"),
    "scan.ocr_echo.capacity": ("容量 {value_1}", "Capacity {value_1}"),
    "scan.ocr_echo.mods": ("MOD {value_1} 张：{value_2}", "MODs ({value_1}): {value_2}"),
    "scan.ocr_echo.weapon": ("武器「{value_1}」", 'Weapon "{value_1}"'),
    "scan.partial_scan_reply.arcane_slot": ("赋能槽", "Arcane slot"),
    "scan.partial_scan_reply.capacity": ("容量", "Capacity"),
    "scan.partial_scan_reply.critical_chance": ("暴击几率", "Critical chance"),
    "scan.partial_scan_reply.critical_multiplier": ("暴击倍率", "Critical multiplier"),
    "scan.partial_scan_reply.panel": ("面板", "Panel"),
    "scan.partial_scan_reply.rank": (" 等级", " rank"),
    "scan.partial_scan_reply.scan_timed_out_fields_read_so": (
        "识卡时间已到，已读到以下字段。",
        "Scan timed out. Fields read so far:",
    ),
    "scan.partial_scan_reply.slot_equipment_ranks": ("逐槽装备与等级", "Slot equipment and ranks"),
    "scan.partial_scan_reply.status_chance": ("触发几率", "Status chance"),
    "scan.partial_scan_reply.total_damage": ("总伤害", "Total damage"),
    "scan.partial_scan_reply.unconfirmed": ("待确认\u3000", "Unconfirmed  "),
    "scan.scanned_damage_result.built_in_estimate": (
        "※ 内置估算 · {note}",
        "※ Built-in estimate · {note}",
    ),
    "scan.scanned_damage_result.built_in_estimate_requires_verified_screenshot": (
        "◆ 原图还有未核对的面板或等级，内置估算暂不可用",
        "◆ Built-in estimate requires verified screenshot stats and ranks",
    ),
    "scan.scanned_damage_result.engine_built_in_estimate": (
        "· 计算：内置估算",
        "· Engine: Built-in estimate",
    ),
    "scan.scanned_damage_result.needs_confirmation": ("◆ 待核对 ", "◆ Needs confirmation "),
    "scan.scanned_damage_result.standalone_engine": ("◆ 独立引擎 ", "◆ Standalone engine "),
    "scan.scanned_damage_result.uses_scanned_loadout": (
        "按已识别的配装计算",
        "Uses the scanned loadout",
    ),
    "vision.vision_gate.bot_is_handling_other_image_requests": (
        "⏳ 机器人正在处理其它识图请求（机器共享资源预算，并发上限 {cap}），请稍后再试",
        "⏳ The bot is handling other image requests (shared resource budget, concurrency limit {cap}), please try again shortly",
    ),
    "vision.vision_gate.is_on_cooldown_please_retry_in": (
        "⏳ {what}太频繁了，请 {left} 秒后再试\n（面板「识卡冷却秒数」可调，设 0 关闭限制）",
        '⏳ {what} is on cooldown, please retry in {left} s\n(adjustable via "Scan cooldown seconds" in the panel; 0 disables the limit)',
    ),
    "damage.command.form.alt_fire": ("副开火", "alt fire"),
    "damage.command.form.base": ("基础形态", "base form"),
    "damage.command.form.incarnon": ("灵化", "incarnon"),
    "engine.validation.boolean": ("须为开启或关闭", "must be a boolean"),
    "engine.validation.combo_tier": ("须为 0–11 的整数", "must be an integer from 0 to 11"),
    "engine.validation.field_error": ("{label} {message}", "{label} {message}"),
    "engine.validation.innate_value": (
        "须为 0.25–0.60 的比例",
        "must be a fraction between 0.25 and 0.60",
    ),
    "engine.validation.nonnegative_integer": ("须为非负整数", "must be a nonnegative integer"),
    "engine.validation.nonnegative_value": (
        "须为有限非负数（{unit}）",
        "must be a finite nonnegative number in {unit}",
    ),
    "engine.validation.override_unsupported": (
        "暂不支持手动覆盖",
        "cannot be overridden in portable replay",
    ),
    "engine.validation.seconds_range": ("须为 0.1–600 秒", "must be 0.1–600 seconds"),
    "engine.validation.unit_interval": ("须在 0–1 之间", "must be between 0 and 1"),
    "scan.calculate_bundled_scan.bundled_model_could_compare_these_evolutions": (
        "当前内置模型无法比较这组进化",
        "The bundled model could not compare these evolutions",
    ),
    "scan.calculate_bundled_scan.same_panel_evolutions_selected_by_highest": (
        "面板未区分的进化按随包可计算输出选最高 {chosen}",
        "Same-panel evolutions selected by highest bundled output: {chosen}",
    ),
    "scan.calculate_bundled_scan.same_panel_evolutions_tied_in_bundled": (
        "面板未区分的进化按随包可计算输出并列选取 {chosen}",
        "Same-panel evolutions tied in the bundled model; used {chosen}",
    ),
    "scan.confirm_bundled_panel.matched_screenshot": (
        "已按截图核对 {mode}{proven}",
        "Matched screenshot: {mode}{proven}",
    ),
    "scan.to_damage_spec.verified_passive_arcane_stats_such_as": (
        "装填和弱点倍率等可确认的赋能常驻数值已计入。触发和叠层效果未计入",
        "Verified passive Arcane stats such as reload and weak-point multiplier are included. Triggers and stacks are excluded.",
    ),
    "damage.target.default_faction": ("默认派系", "default faction"),
    "damage.footer.target": ("{faction} {level}级", "{faction} Lv {level}"),
    "damage.footer.against": ("{weapon} 对 {target}", "{weapon} vs {target}"),
    "scan.ocr_echo.not_read": ("未读出", "not read"),
    "scan.ocr_echo.no_mods": ("无", "none"),
    "scan.weapon.heading": (
        "◆ 武器：{name}｜{category}｜MR{mastery}",
        "◆ Weapon: {name}｜{category}｜MR{mastery}",
    ),
    "scan.weapon.heading_names": (
        "◆ 武器：{name}（{english}）｜{category}｜MR{mastery}",
        "◆ Weapon: {name} ({english})｜{category}｜MR{mastery}",
    ),
    "scan.observation.raw": ("原始识别：{text}", "Raw scan: {text}"),
    "scan.observation.unconfirmed_raw": (
        "待确认 · 原始识别：{text}",
        "Unconfirmed · Raw scan: {text}",
    ),
    "scan.rank.supplied": ("提供容量{drain}", "Capacity supplied {drain}"),
    "scan.rank.capacity": ("容量{drain}", "Cap {drain}"),
    "scan.rank.capacity_rank_max": ("{capacity}→{rank}/{maximum}", "{capacity}→{rank}/{maximum}"),
    "scan.rank.capacity_rank": ("{capacity}→{rank}级", "{capacity}→Rank {rank}"),
    "scan.quality.review": ("结果待核对", "Review the result"),
    "scan.check.other": ("面板", "Panel"),
    "scan.quality.weapon_missing": ("武器未确认", "Weapon not confirmed"),
    "scan.quality.weapon_name_unconfirmed": (
        "武器名只匹配到片段，型号未确认",
        "Only part of the weapon name matched; variant unconfirmed",
    ),
    "scan.quality.mods_missing": ("未读到已装备 MOD", "No equipped mods were read"),
    "scan.quality.mods_overread": (
        "卡片数量超过武器升级槽位上限，疑似混入仓库卡",
        "More cards than the weapon has upgrade slots; inventory cards may be mixed in",
    ),
    "scan.quality.equipment_unconfirmed": (
        "装备区补读未能确认，姿态或特殊槽可能漏读",
        "Equipment area re-read not confirmed; the stance or special slots may be missed",
    ),
    "scan.quality.pips_unmatched_row": (
        "像素检测到已装备卡行尚未对应到识别清单",
        "Equipped card rows detected by pixels are not matched to the scan list",
    ),
    "scan.quality.unknown_mod": ("有 MOD 名称未能识别", "Some mod names could not be recognized"),
    "scan.quality.rank_unknown": (
        "有可计算 MOD 的等级未确定",
        "Some calculable mods have an undetermined rank",
    ),
    "scan.quality.slot_rank_unknown": (
        "有已装槽位的等级未确认",
        "Some equipped ranks are unconfirmed",
    ),
    "scan.quality.mod_name_incomplete": (
        "有 MOD 名称只读到片段，候选尚未确认",
        "Some mod names were only partly read; candidates are unconfirmed",
    ),
    "scan.quality.riven_uncalculated": (
        "裂罅紫卡的随机词条数值未读取，无法完整折算配卡",
        "Riven random stat values were not read; the build cannot be fully converted",
    ),
    "scan.quality.mods_underread": (
        "识别卡数少于像素检测到的已装备卡数下界",
        "Fewer cards scanned than the lower bound detected by pixels",
    ),
    "scan.quality.panel_conflict": ("面板数字冲突", "Conflicting panel values"),
    "scan.quality.panel_structure": ("面板不是字段对象", "Panel is not a field object"),
    "scan.quality.slot_binding_unknown": (
        "部分卡片未能与原图槽位唯一对应",
        "Some cards could not be uniquely matched to image slots",
    ),
    "scan.quality.visible_slot_unread": (
        "像素观测到的装备候选槽仍有未对应卡片",
        "Equipment slots seen by pixels still have unmatched cards",
    ),
    "scan.quality.layout_coverage_unknown": (
        "装备区、空槽及特殊槽完整边界尚未核实",
        "Full bounds of the equipment area, empty slots and special slots are unverified",
    ),
    "scan.quality.inventory_in_loadout": (
        "识别清单有卡片定位到仓库候选区，未作为完整配卡采信",
        "Some scanned cards were located in the inventory area; not accepted as a full build",
    ),
    "scan.check.total": ("总伤害", "Total Damage"),
    "scan.check.damage_sum": ("伤害分项合计", "Damage breakdown total"),
    "scan.check.rows_multishot": ("行和×多重", "Row Sum x Multishot"),
    "scan.check.rows_evolution": (
        "行和×多重（含进化显示差额）",
        "Row Sum x Multishot (with evolution display difference)",
    ),
    "scan.check.total_row": ("总伤害行", "Total Damage Row"),
    "scan.check_note.evolution": (
        "总计采用已核对的进化显示口径",
        "The total uses the verified evolution display rule",
    ),
    "scan.check_note.incomplete": (
        "伤害行未完整对应总计，可能漏行或串行；请核对原图",
        "Damage rows do not fully match the total (rows may be missed or merged); please check the original image",
    ),
    "scan.note.stance_rank": (
        "姿态/光环等级由提供容量反推",
        "Stance/aura rank inferred from the capacity it provides",
    ),
    "scan.note.polarity_match": (
        "槽位极性匹配（容量减半）",
        "Slot polarity match (capacity halved)",
    ),
    "scan.note.drain_unread": ("没读到卡片容量数字", "Card capacity number was not read"),
    "scan.note.drain_unavailable": (
        "库中缺少该卡容量元数据",
        "Capacity metadata for this card is missing from the database",
    ),
    "scan.note.rank_conflict": (
        "容量与数字颜色没有兼容等级",
        "No rank is compatible with both the capacity and the number color",
    ),
    "scan.note.rank_above_max": ("豆数超过该卡等级上限", "Pip count exceeds this card's max rank"),
    "scan.note.rank_ambiguous": (
        "辅助槽容量存在多个等级解，未取得独立豆子证据，等级未确定",
        "The auxiliary slot capacity has several rank solutions and no independent pip evidence was found; rank undetermined",
    ),
    "scan.note.weapon_unread": ("没读到武器名", "Weapon name was not read"),
    "scan.note.total_unread": (
        "⚠ 面板总伤没读到，伤害行无法交叉验证 —— 数字可能有误，请自行核对",
        "⚠ The panel total damage was not read, so damage rows cannot be cross-checked; numbers may be wrong, please verify yourself",
    ),
    "damage.command.evolution": ("进化 {code}", "evolve {code}"),
    "engine.fixed_reply.target": (
        "· {target} Lv{level} · {difficulty} · {hit} · {defense}",
        "· {target} Lv{level} · {difficulty} · {hit} · {defense}",
    ),
    "damage.card.weapon": (
        "· 武器\u3000{weapon}｜MR{mastery}",
        "· Weapon\u3000{weapon}｜MR{mastery}",
    ),
    "damage.hit.no_crit_suffix": ("｜{damage}（无暴击）", "｜{damage} (no crit)"),
    "damage.cadence.ammo_cost": (
        "（弹匣 {magazine} ÷ 每发耗 {ammo} 弹 = {shots} 发",
        " (magazine {magazine} ÷ {ammo} ammo per shot = {shots} shots",
    ),
    "damage.cadence.magazine": ("（{size} 发弹匣", " ({size}-shot magazine"),
    "damage.panel.details": ("（{details}）", " ({details})"),
    "damage.panel.multishot_suffix": ("｜多重 {value}", "｜Multishot {value}"),
    "damage.enemy.shield": (" / 护盾 {value}", " / Shield {value}"),
    "damage.enemy.armor": (" / 护甲 {value}", " / Armor {value}"),
    "damage.target.unarmored": ("（无护甲）", " (no armor)"),
    "damage.target.reduction": ("（减免 {reduction}%）", " ({reduction}% reduction)"),
    "damage.target.armor_cap": ("［已达 2700 上限］", " [2700 cap reached]"),
    "damage.stance.forced_suffix": ("｜强制异常 {procs}", "｜Forced procs: {procs}"),
    "damage.stance.no_forced_suffix": ("｜无强制异常", "｜No forced procs"),
    "damage.error.missing_data": ("数据缺失，无法计算", "Data missing, cannot calculate"),
    "damage.error.help": (
        "换英文名或完整中文名再试；「伤害」不带参数可看用法。",
        'Try the exact English name and retry; send "damage" with no arguments for usage.',
    ),
    "damage.mods.not_counted": ("未计入", "not counted"),
    "damage.cadence.no_ammo": (
        "（该形态不耗弹，无装填循环）",
        " (this form uses no ammo, no reload cycle)",
    ),
    "damage.cadence.no_reload": (
        "（不装填：射击间隔只看射速，面板装填时间不起作用；wiki 葬铭 Notes）",
        " (no reload: shot interval depends on fire rate only, panel reload time has no effect; wiki Notes)",
    ),
    "damage.cadence.nock": (
        "（未蓄力点按：每发一次上弦，循环已含装填）",
        " (uncharged taps: one nock per shot, cycle already includes reload)",
    ),
    "damage.cadence.bow": (
        "（弓：有效射速已按 1/(蓄力 + 上弦) 含装填，爆发 = 持续）",
        " (bow: effective fire rate already uses 1/(charge + nock) incl. reload, burst = sustained)",
    ),
    "scan.observation.unread": ("空", "empty"),
    "engine.ensure_portable.invalid_runtime": (
        "独立引擎运行包无效",
        "The standalone engine runtime is invalid",
    ),
    "engine.ensure_running.manager_closing": (
        "伤害引擎管理器正在关闭",
        "The damage engine manager is shutting down",
    ),
    "damage.form.uncharged": ("未蓄力", "Uncharged"),
}
# 三语均有内置文案。旧版协议 2 语言包装载时仍校验其原有必填消息。
_BUILTIN_MESSAGES = {
    "bounty.fornax": ("熔城（熔城联盟）", "Fornax (Fornax Alliance)", "焚市（焚市聯盟）"),
    "bounty.docks": ("万生巢 90-BF", "Manifold 90-BF", "生成場 90-BF"),
    "bounty.junkyard": ("长者锈园", "Elder Rustgarden", "長老鏽苑"),
    "bounty.casino": ("终绽休息室", "Lastbloom Lounge", "末花貴賓室"),
    "bounty.direct": ("路线 1（直进）", "Route 1 (Direct)", "路線 1（直進）"),
    "bounty.via": ("路线 2（串图）", "Route 2 (Via another hub)", "路線 2（串圖）"),
    "bounty.both": ("路线 1 / 2", "Route 1 / 2", "路線 1 / 2"),
    "bounty.route_note": (
        "※ DE 当前存在串图现象，终绽赏金可能随进入路线变化。",
        "※ Due to a known DE issue, Lastbloom bounties may vary by entry route.",
        "※ DE 目前存在串圖現象，末花賞金可能隨進入路線變化。",
    ),
    "api.source_community_ws": ("社区世界状态", "Community world state", "社群世界狀態"),
    "api.de_worldstate_denied": (
        "DE 数据源拒绝访问（HTTP 403）。",
        "A DE data source denied access (HTTP 403).",
        "DE 資料源拒絕存取（HTTP 403）。",
    ),
    "api.community_snapshot_expired": (
        "社区世界状态快照已过期，请稍后再试。",
        "The community world state snapshot has expired. Please try again later.",
        "社群世界狀態快照已過期，請稍後再試。",
    ),
    "api.community_snapshot_future": (
        "社区世界状态快照的时间超前，请稍后再试。",
        "The community world state snapshot is dated in the future. Please try again later.",
        "社群世界狀態快照的時間超前，請稍後再試。",
    ),
    "vision.budget_exhausted": (
        "视觉调用次数已达上限，请稍后再试。",
        "The vision call limit has been reached. Please try again shortly.",
        "視覺呼叫次數已達上限，請稍後再試。",
    ),
    "subscription.missing_owner": (
        "无法确认发送者，未创建订阅。",
        "The sender could not be identified. No subscription was created.",
        "無法確認發送者，未建立訂閱。",
    ),
    "subscription.duration_zero": (
        "订阅时长须大于 0，不能为 0",
        "Subscription duration must be greater than 0",
        "訂閱時長須大於 0，不能為 0",
    ),
    "subscription.duration_zero_fix": (
        "请填写正时长（如 2小时 / 3天），或省略时长表示单次命中后取消",
        "Use a positive duration (e.g. 2h / 3d), or omit it for a one-shot alert",
        "請填寫正時長（如 2小時 / 3天），或省略時長表示單次命中後取消",
    ),
    "subscription.receipt_cancel": (
        "· 仅取消这条　{command} #{sid}",
        "· Cancel this watch　{command} #{sid}",
        "· 僅取消這條　{command} #{sid}",
    ),
    "subscription.help_cancel_id": (
        "· 按编号取消　{command} #编号（只取消对应的一条）",
        "· Cancel one　{command} #ID (use the 8 chars on the receipt)",
        "· 依編號取消　{command} #編號（只取消對應的一條）",
    ),
    "subscription.cancel_id_invalid": (
        "订阅编号格式不正确，未取消任何订阅",
        "Invalid watch ID. Nothing was cancelled.",
        "訂閱編號格式不正確，未取消任何訂閱",
    ),
    "subscription.cancel_id_not_found": (
        "未找到可取消的唯一订阅，请核对当前会话和回执编号。",
        "No single watch you can cancel here. Check the conversation and receipt.",
        "找不到可取消的唯一訂閱，請核對目前會話與回執編號。",
    ),
    "subscription.cancel_id_done": (
        "◆ 已取消订阅　{sid}",
        "◆ Watch cancelled　{sid}",
        "◆ 已取消訂閱　{sid}",
    ),
    "natahgasa.vendor": ("娜塔喀萨（Natahgasa）", "Natahgasa", "娜塔咖薩（Natahgasa）"),
    "natahgasa.week_title": ("{vendor}周商店", "{vendor} Weekly Shop", "{vendor}週商店"),
    "natahgasa.stale_suffix": (
        "（上期 · 等待本周更新）",
        " (Previous Week · Awaiting Update)",
        "（上期 · 等待本週更新）",
    ),
    "natahgasa.pending_suffix": (
        "（等待本周更新）",
        " (Awaiting Update)",
        "（等待本週更新）",
    ),
    "natahgasa.count": (
        "◆ 本周货单：{v1} 件",
        "◆ This week's wares: {v1} items",
        "◆ 本週貨單：{v1} 件",
    ),
    "natahgasa.stale_count": (
        "◆ 上期货单：{v1} 件（已过期，等待本周更新）",
        "◆ Previous week's wares: {v1} items (expired, awaiting update)",
        "◆ 上期貨單：{v1} 件（已過期，等待本週更新）",
    ),
    "natahgasa.updated": ("｜更新时间 {when}", " ｜ Updated {when}", "｜更新時間 {when}"),
    "natahgasa.refresh": (
        "｜下次刷新 {remaining}",
        " ｜ Next reset {remaining}",
        "｜下次刷新 {remaining}",
    ),
    "natahgasa.when_parens": ("（{when}）", " ({when})", "（{when}）"),
    "natahgasa.inventory": ("◆ 货单", "◆ Wares", "◆ 貨單"),
    "natahgasa.stale_inventory": (
        "◆ 上期货单（仅供参考，未自动顺延）",
        "◆ Previous Week's Wares (expired; not carried over)",
        "◆ 上期貨單（僅供參考，未自動順延）",
    ),
    "natahgasa.columns": ("　商品　材料消耗", "　Item　Resource Cost", "　商品　材料消耗"),
    "natahgasa.weekly_limit": (" 周限{limit}", " limit {limit}/wk", " 週限{limit}"),
    "natahgasa.personal_remaining": (" 余{remaining}", " {remaining} left", " 餘{remaining}"),
    "natahgasa.snapshot_note": (
        "※ 每周一 00:00 UTC 轮换（熔城联盟 5 级解锁）；商品与材料消耗随机刷新，角标 [N] 为标注份数，发「娜塔喀萨 刷新」立即重抓",
        '※ Rotates every Monday 00:00 UTC (Fornax Alliance Rank 5); wares and costs rotate weekly; [N] marks stack/badge count; send "natahgasa refresh" to re-fetch',
        "※ 每週一 00:00 UTC 輪換（焚市聯盟 5 級解鎖）；商品與材料消耗隨機刷新，角標 [N] 為標註份數，傳「娜塔咖薩 刷新」立即重抓",
    ),
    "natahgasa.stale_note": (
        "※ ⚠ 当前展示为上期过期缓存（按周一 00:00 UTC 划周，不自动顺延）；待社区快照或英文 Wiki 更新后发「娜塔喀萨 刷新」获取本周货单",
        '※ ⚠ Showing previous week\'s expired cache (weekly reset Monday 00:00 UTC; never carried over); send "natahgasa refresh" once updated',
        "※ ⚠ 目前顯示為上期過期快取（按週一 00:00 UTC 劃週，不自動順延）；待社群快照或英文 Wiki 更新後傳「娜塔咖薩 刷新」取得本週貨單",
    ),
    "natahgasa.pending_status": (
        "◆ 状态：本周货单等待更新，暂未获取到有效快照",
        "◆ Status: This week's wares are awaiting update; no valid snapshot yet",
        "◆ 狀態：本週貨單等待更新，暫未取得有效快照",
    ),
    "natahgasa.pending_note": (
        "※ 每周一 00:00 UTC 轮换（熔城联盟 5 级解锁）；货单以英文 Wiki《Natahgasa》Wares 更新日期为准，可发「娜塔喀萨 刷新」重试",
        '※ Rotates every Monday 00:00 UTC (Fornax Alliance Rank 5); verified by the update date on the English Wiki Natahgasa Wares section; send "natahgasa refresh" to retry',
        "※ 每週一 00:00 UTC 輪換（焚市聯盟 5 級解鎖）；貨單以英文 Wiki《Natahgasa》Wares 更新日期為準，可傳「娜塔咖薩 刷新」重試",
    ),
    "subscription.group_limit_fix": (
        "请用「蹲 {event} 取消」清理自己的订阅，或请管理员清理已无用的订阅。",
        'Use "subscribe {event} cancel" to remove your own watch, or ask an admin to remove unused watches.',
        "請用「蹲 {event} 取消」清理自己的訂閱，或請管理員清理已無用的訂閱。",
    ),
    "subscription.owner_limit": (
        "你在本群的蹲订阅已达上限（{limit} 条）",
        "You have reached your watch subscription limit in this group ({limit}).",
        "你在本群的蹲訂閱已達上限（{limit} 條）",
    ),
    "subscription.updated": (
        "◆ 已更新订阅 #{sid}｜{event}｜{duration}",
        "◆ Updated subscription #{sid}｜{event}｜{duration}",
        "◆ 已更新訂閱 #{sid}｜{event}｜{duration}",
    ),
    "ocr.setup.unsupported": (
        "自动部署支持 Linux x86_64 和 ARM64（glibc 2.28+）、Windows x86_64、macOS 14+ Apple Silicon，均需 64 位 CPython 3.12。当前平台请展开下方「高级」手动填写环境路径。",
        "Automatic setup requires 64-bit CPython 3.12 on Linux x86_64 or ARM64 (glibc 2.28+), Windows x86_64, or macOS 14+ on Apple Silicon. On this platform, open Advanced below and enter your environment paths.",
        "自動部署支援 Linux x86_64 與 ARM64（glibc 2.28+）、Windows x86_64、macOS 14+ Apple Silicon，皆需 64 位 CPython 3.12。目前平台請展開下方「進階」手動填寫環境路徑。",
    ),
    "engine.install_hint": (
        "请管理员前往运维面板「伤害引擎」安装并启用独立 Rust 引擎，或配置远程引擎地址，再到「指令开关」开启此功能。",
        "Ask an administrator to install and enable the standalone Rust engine or configure a remote engine URL in the Damage Engine panel, then enable this command in Command Switches.",
        "請管理員前往管理面板「傷害引擎」安裝並啟用獨立 Rust 引擎，或設定遠端引擎網址，再到「指令開關」啟用此功能。",
    ),
    "scan.help.engine_target": (
        "· 示例　识卡伤害 C系 120级",
        "· Example　scandamage Corpus lv120",
        "· 範例　識卡傷害 Corpus 120級",
    ),
    "scan.panel.conditional_effects": (
        "面板核验只计常驻加成，已识别的 MOD 还有条件效果。",
        "The panel check uses permanent bonuses. Some identified mods also have conditional effects.",
        "面板核驗只計常駐加成，已辨識的 MOD 還有條件效果。",
    ),
    "damage.help.engine_example": (
        "伤害 布莱顿 Prime 膛线 标准靶",
        "damage Braton Prime Serration benchmark",
        "傷害計算 卡拉克 膛線",
    ),
    "damage.help.engine_rifle": (
        "· 步枪　伤害 布莱顿 Prime 膛线 标准靶",
        "· Rifle　damage Braton Prime Serration benchmark",
        "· 步槍　傷害計算 卡拉克 膛線",
    ),
    "damage.help.engine_equipment": (
        "· 赋能和 MOD 可指定等级，灵化进化可用编号。",
        "· Specify ranks for Arcanes and mods, and use codes to select Incarnon evolutions.",
        "· 賦能與 MOD 可指定等級，靈化進化可用編號。",
    ),
    "engine.unsupported_options": (
        "独立引擎暂不支持这组手填加成或战斗条件。请调整配装或靶标参数后重试。",
        "The standalone engine does not support these bonuses or combat conditions. Adjust the loadout or target and try again.",
        "獨立引擎暫不支援這組手填加成或戰鬥條件。請調整配裝或靶標參數後再試。",
    ),
    "scan.equipment.name": ("装备　{name}", "Equipment　{name}", "裝備　{name}"),
    "scan.text.usage": (
        "也可直接发送「识卡 装备名、MOD、赋能、进化名或面板词条」。",
        "You can also type scan followed by equipment, mod, arcane, evolution or stat names.",
        "也可直接輸入「識卡 裝備名、MOD、賦能、進化名或面板屬性」。",
    ),
    "scan.text.title": ("配卡词条识别", "Loadout terms", "配裝詞條辨識"),
    "scan.text.too_long": (
        "请分开发送，每次最多 {count} 个词。",
        "Split the text into groups of up to {count} words.",
        "請分開傳送，每次最多 {count} 個詞。",
    ),
    "scan.panel_invalid.unit": (
        "{field}的单位与面板属性不符",
        "The unit does not match the {field} stat.",
        "{field}的單位與面板屬性不符",
    ),
    "scan.panel_invalid.shape": (
        "{field}混入了多个属性或嵌套读数",
        "The {field} row contains multiple stats or nested values.",
        "{field}混入了多個屬性或巢狀讀值",
    ),
    "scan.quality.equipment_stats_missing": (
        "已识别装备，缺少对应的武器基础面板，无法复算伤害",
        "Equipment identified. Damage calculation requires a matching weapon stat profile.",
        "已辨識裝備，缺少對應的武器基礎面板，無法重算傷害",
    ),
    "scan.quality.mod_stats_missing": (
        "已识别 MOD，当前伤害库缺少该卡的装备规则或效果",
        "Mod identified. Its mounting rules or effects are missing from the damage catalog.",
        "已辨識 MOD，目前傷害資料缺少此卡的裝備規則或效果",
    ),
    "scan.quality.evolution_unconfirmed": (
        "应感进化选项与武器、层级或面板不符，请核对进化名称",
        "Check the Incarnon evolution name against this weapon, tier and stat panel.",
        "請核對應感進化名稱是否與這件武器、層級及面板相符",
    ),
    "scan.evolution.selected": ("进化　{options}", "Evolution　{options}", "進化　{options}"),
    "market.group_buy_invalid": (
        "合购清单中的每件物品都需要名称和正整数数量。",
        "Each group buy item needs a name and a positive whole quantity.",
        "合購清單中的每件物品都需要名稱和正整數數量。",
    ),
    "riven.ocr.possible_weapon": (
        "疑似目标武器：{candidates}。{count} 条词条数值均与倾向 {disposition} 的范围吻合，请核对卡面名称。",
        "Possible weapon: {candidates}. All {count} stat values fit disposition {disposition}. Please confirm the name on the card.",
        "疑似目標武器：{candidates}。{count} 條屬性數值均符合傾向 {disposition} 的範圍，請核對卡面名稱。",
    ),
    "calendar.season_only": ("◆ 本季：{season}季", "◆ Season: {season}", "◆ 本季：{season}"),
    "calendar.month_day": ("{month}月{day}日", "{month} {day}", "{month}月{day}日"),
    "riven.traits.reference_drivers": (
        "· 参考配装 · {drivers}",
        "· Reference build · {drivers}",
        "· 參考配裝 · {drivers}",
    ),
    "riven.traits.duplicate_crit_loss": (
        "※ {name}只复制一阶黄暴。暴击率超过 100% 后，部分黄暴升为橙暴，可复制的命中变少。",
        "※ {name} repeats only yellow crits. Above 100% crit chance, some turn orange and lose the extra hit.",
        "※ {name}只複製一階黃暴。暴擊機率超過 100% 後，部分黃暴升為橙暴，可複製的命中變少。",
    ),
    "riven.traits.noncrit_evolution": (
        "{name} {choice}（非暴击有 50% 几率增伤 2000%）",
        "{name} {choice} (50% chance for +2000% damage on non-crits)",
        "{name} {choice}（非暴擊有 50% 機率增傷 2000%）",
    ),
    "riven.traits.noncrit_loss": (
        "※ 暴击率越高，能触发进化增伤的非暴击命中越少。",
        "※ Higher crit chance leaves fewer non-critical hits that can trigger the evolution bonus.",
        "※ 暴擊機率越高，能觸發進化增傷的非暴擊命中越少。",
    ),
    "riven.traits.heat_mods": ("火焰 MOD ×{count}", "Heat mods ×{count}", "火焰 MOD ×{count}"),
    "riven.traits.heat_damage": ("火焰伤害", "Heat damage", "火焰傷害"),
    "riven.traits.influence_spread": (
        "电击触发可扩散元素异常",
        "Electric procs can spread elemental status",
        "電擊觸發可擴散元素異常",
    ),
    "riven.traits.short_status_ticks": (
        "※ 缩短触发持续时间会减少持续伤害跳数。火焰触发若不足 1 秒，连首跳也会失去。",
        "※ Shorter status duration cuts damage ticks. A Heat proc lasting less than 1 s misses its first tick.",
        "※ 縮短狀態持續時間會減少持續傷害次數。火焰觸發若不足 1 秒，連首次持續傷害也會失去。",
    ),
    "language.pack_install_guide": (
        "请在管理面板的语言包区恢复「{language}」。",
        "Restore {language} under Language Packs in the admin panel.",
        "請在管理面板的語言包區恢復「{language}」。",
    ),
    "font.pack_missing": (
        "缺少卡片字体，已用原语言显示文字。可在管理面板恢复字体包。",
        "Card fonts are missing. Showing text in the selected language. Restore the font pack in the admin panel.",
        "缺少卡片字型，已用原語言顯示文字。可在管理面板恢復字型包。",
    ),
    "font.pack_invalid": (
        "卡片字体校验失败，已用原语言显示文字。可在管理面板重新安装字体包。",
        "Card font verification failed. Showing text in the selected language. Reinstall the font pack in the admin panel.",
        "卡片字型驗證失敗，已用原語言顯示文字。可在管理面板重新安裝字型包。",
    ),
    "font.pack_coverage": (
        "字体缺少卡片所需字形，已用原语言显示文字。",
        "The font lacks glyphs for this card. Showing text in the selected language.",
        "字型缺少卡片所需字形，已用原語言顯示文字。",
    ),
    "admin.word.language": ("语言", "language", "語言"),
    "admin.word.reset": ("默认", "default", "預設"),
    "time.hours": ("{hours}小时", "{hours}h", "{hours} 小時"),
    "time.days": ("{days}天", "{days}d", "{days} 天"),
    "time.compact_hours": ("{hours}小时", "{hours}h", "{hours}時"),
    "time.compact_minutes": ("{minutes}分", "{minutes}m", "{minutes}分"),
    "time.compact_hours_and_minutes": (
        "{hours}小时{minutes}分",
        "{hours}h {minutes}m",
        "{hours}時 {minutes}分",
    ),
    "time.arrives_in": ("{duration} 后抵达", "in {duration}", "{duration}後抵達"),
    "tenet.vendor_note.full": (
        "可在中继站找 {vendor} 用 {currency} 兑换，无需声望。",
        "Exchange {currency} with {vendor} at a relay. No Standing is required.",
        "可在中繼站向 {vendor} 用 {currency} 兌換，無須聲望。",
    ),
    "currency.ducats_compact": ("{amount}杜", "{amount} Ducats", "{amount} 杜卡德"),
    "currency.alert_k": ("{amount}千现金", "{amount}K cr", "{amount}千現金"),
    "currency.alert_wan": ("{amount}万现金", "{amount}0K cr", "{amount}萬現金"),
    "currency.credits_k": ("{amount}千现金", "{amount}k Credits", "{amount} 千現金"),
    "currency.credits_wan_compact": (
        "{amount}万现金",
        "{amount}0k Credits",
        "{amount} 萬現金",
    ),
    "currency.qty_wan": ("{amount}万", "{amount}0K", "{amount}萬"),
    "currency.qty_k": ("{amount}千", "{amount}K", "{amount}千"),
    "baro.forecast_hint.tc_command": (
        "※ 下期预测：奸商 预测（Wiki 记录 {value_1} 次）",
        "※ Next visit: baro predict ({value_1} Wiki records)",
        "※ 下期預測：虛空商人 預測（Wiki 記錄 {value_1} 次）",
    ),
    "baro.predict_row_compact": (
        "　上次 {last} ｜ 已隔 {silent} 次（平均 {gap}）｜ 回归度 {score}",
        "　Last {last} ｜ {silent} visits since (avg. {gap}) ｜ Return score {score}",
        "　上次 {last} ｜ 已隔 {silent} 次（平均 {gap}）｜ 回歸度 {score}",
    ),
    "baro.predict_compact_note": (
        "※ 非官方预测。回归度 = 缺席次数 ÷ 平均上架间隔，越接近 1 越可能回归。",
        "※ Unofficial forecast. Return score = missed visits ÷ average listing gap. Closer to 1 means more likely to return.",
        "※ 非官方預測。回歸度 = 缺席次數 ÷ 平均上架間隔，越接近 1 越可能回歸。",
    ),
    "rank.overview_price_note": (
        "※ 真实成交：当前取近 48 小时中位价，上期取前一 48 小时。挂单用「wm 物品名」。",
        "※ Completed trades. Current and previous medians cover consecutive 48h periods. For listings, use wm <item>.",
        "※ 實際成交：目前取近 48 小時中位價，上期取前一個 48 小時。掛單請用「wm 物品名」。",
    ),
    "rank.list_price_note": (
        "※ 真实成交：当前和上期各取 48 小时中位价，MOD 按 0 级统计。",
        "※ Completed trades. Current and previous medians cover 48h each. MODs count at rank 0.",
        "※ 實際成交：目前和上期各取 48 小時中位價，MOD 以 0 級成交統計。",
    ),
    "rank.compact_leader": (
        "◆ 榜首：{v1}｜{v2}",
        "◆ Top: {v1}｜{v2}",
        "◆ 第一名：{v1}｜{v2}",
    ),
    "rank.compact_list_heading": (
        "◆ 前 {v1} 名",
        "◆ Top {v1}",
        "◆ 前 {v1} 名",
    ),
    "relic_open.compact_drops": (
        "◆ 各纪元可刷遗物：",
        "◆ Farmable relics by era: ",
        "◆ 各紀元可刷遺物：",
    ),
    "valence.choose_element": (
        "◆ 元素：{elements}（任选一种）",
        "◆ Element: {elements} (choose one)",
        "◆ 元素：{elements}（擇一）",
    ),
    "rank.trade_threshold": (
        "※ 近 48 小时至少成交 {count} 笔才入榜。",
        "※ Rankings require at least {count} trades in the past 48h.",
        "※ 近 48 小時至少成交 {count} 筆才列入排行。",
    ),
    "relic_open.compact_order": (
        "※ 同纪元无尽优先。无尽每轮可开遗物，第 5 / 10 轮另送遗物。只开一两把可选速刷。",
        "※ Endless comes first within each era. Open a relic each round, with bonus relics at rounds 5 and 10. Pick Quick for one or two relics.",
        "※ 同紀元優先列無盡。每輪可開遺物，第 5／10 輪另送遺物。只開一兩把可選速刷。",
    ),
    "relic_open.compact_storm": (
        "※ 九重天裂隙有额外奖励。导航台可接下一场，速刷优先地球 / 土星前哨战。",
        "※ Void Storms give a bonus reward. Start the next one from navigation. For quick runs, pick Earth / Saturn Proxima Skirmish.",
        "※ 虛空風暴有額外獎勵。導航台可接下一場，速刷優先選地球／土星前哨戰。",
    ),
    "relic_open.compact_limit": (
        "※ 共 {v1} 场，显示前 {v2} 场。",
        "※ Showing the first {v2} of {v1} fissures.",
        "※ 共 {v1} 場，顯示前 {v2} 場。",
    ),
    "valence.same_weapon": (
        "※ 只可融合两把同款武器。",
        "※ Fusion requires two copies of the same weapon.",
        "※ 只能融合兩把同款武器。",
    ),
    "valence.keep_investment": (
        "※ 保留投入较多的武器。材料的催化剂、Forma、架式 Forma 和透镜不会转移。",
        "※ Keep the more invested weapon. The donor's Catalyst, Forma, Stance Forma and Lens do not transfer.",
        "※ 保留投入較多的武器。材料上的催化劑、Forma、架式 Forma 和專精晶體不會轉移。",
    ),
    "language.tc_install_guide": (
        i18n.TC_INSTALL_GUIDE,
        "Select Traditional Chinese (install language pack) in the admin panel’s language menu.",
        i18n.TC_INSTALL_GUIDE,
    ),
    "admin.platform.pc": ("国际服", "PC", "國際服"),
    "admin.platform.ps": ("国际服", "PlayStation", "國際服"),
    "admin.platform.xb": ("国际服", "Xbox", "國際服"),
    "admin.platform.sw": ("国际服", "Nintendo Switch", "國際服"),
    "wiki.modular_note.kitgun": (
        "说明：组合枪部件的实际数值见组装后的武器。",
        "Note: See the assembled Kitgun for its stats.",
        "說明：組合槍部件的實際數值請見組裝後的武器。",
    ),
    "wiki.modular_note.amp": (
        "说明：增幅器部件的实际数值见组装后的武器。",
        "Note: See the assembled Amp for its stats.",
        "說明：增幅器部件的實際數值請見組裝後的武器。",
    ),
    "construction.unnamed_project": ("项目 {number}", "Project {number}", "項目 {number}"),
    "construction.unnamed_event": ("事件未识别", "Event unidentified", "事件未識別"),
    "construction.unnamed_source": (
        "※ DE ProjectPct 仅提供该槽位的进度",
        "※ DE ProjectPct provides only the progress for this slot",
        "※ DE ProjectPct 僅提供該欄位的進度",
    ),
    "engine.local_runtime_missing": (
        "独立引擎未运行或无法连接",
        "The local standalone engine is not installed, and no running simulation service was reached",
        "獨立引擎未運行或無法連線",
    ),
    "engine.request.timeout": (
        "完整模拟服务无法连接或响应无效",
        "Simulation service request timed out",
        "完整模擬服務無法連接或響應無效",
    ),
    "engine.install.prerequisites": (
        "自动部署需要在插件主机准备 Git、Bash 和 Rust 1.97 或更新版本",
        "Automatic installation requires Git, Bash, and Rust 1.97 or later on the plugin host",
        "自動部署需要在外掛主機準備 Git、Bash 與 Rust 1.97 或更新版本",
    ),
    "engine.install.portable_failed": (
        "完整模拟引擎安装未完成（{detail}）",
        "Full simulation engine installation failed ({detail})",
        "完整模擬引擎安裝未完成（{detail}）",
    ),
    "engine.install.portable_failed_summary": (
        "完整模拟引擎安装未完成",
        "Full simulation engine installation failed",
        "完整模擬引擎安裝未完成",
    ),
    "engine.install.download": ("下载引擎源码", "Downloading engine source", "下載引擎原始碼"),
    "engine.install.build": ("编译引擎", "Building the engine", "編譯引擎"),
    "engine.install.verify": ("验证引擎版本", "Verifying the engine version", "驗證引擎版本"),
    "engine.install.start": ("启动本机引擎", "Starting the local engine", "啟動本機引擎"),
    "engine.install.phase_failed_detail": (
        "{phase}失败（{detail}）",
        "{phase} failed ({detail})",
        "{phase}失敗（{detail}）",
    ),
    "engine.install.phase_failed": ("{phase}失败", "{phase} failed", "{phase}失敗"),
    "scan.panel_conflict.field": (
        "面板{field}同指标读数存在冲突",
        "Conflicting panel values for {field}",
        "同一面板屬性「{field}」的讀值不一致",
    ),
    "scan.card_lines.scan_mods.one": (
        "◆ 识别：{n_mods} 张卡{cap}{verdict}",
        "◆ Scan: {n_mods} mod{cap}{verdict}",
        "◆ 辨識：{n_mods} 張卡{cap}{verdict}",
    ),
    "lich.auctions.one": (
        "{weapon} 玄骸拍卖（{count}条{filters}）",
        "{weapon} Lich Weapon Auctions ({count} listing{filters})",
        "{weapon} 武器拍賣（{count} 筆{filters}）",
    ),
    "help.row.rank": (
        "排行 [类别]　WM 成交价排行",
        "rank [category]　WM price rankings",
        "排行 [類別]　WM 成交價排行：戰甲／MOD／賦能／遺物等",
    ),
    "help.row.natahgasa_shop": (
        "娜塔喀萨 / 言录使　Tau 周商店｜苦栓周常（加 刷新 立即重抓）",
        "natahgasa / acrichis　Tau weekly shop | Acrithis wares (+ refresh)",
        "娜塔咖薩 / 渡域商店　Tau 週商店｜渡域每週貨單（加 刷新 立即重抓）",
    ),
    "help.row.drops_wfplan": (
        "掉落 词 / MOD 词 / 远征 物品　双向掉落表｜MOD 检索｜遗物路线概率规划",
        "drops / mod / wfplan　Drop lookup | Mod search | Relic route planner",
        "掉落 詞 / MOD 詞 / 遠征 物品　雙向掉落表｜MOD 檢索｜遺物路線機率規劃",
    ),
    "help.row.player_daily": (
        "今日 / 清单 / 缺件 / 精通　今日轮换｜日常周常打卡｜Prime 缺件｜装备精通",
        "today / checklist / foundry / mastery　Daily digest | Checklist | Foundry | Mastery",
        "今日 / 清單 / 缺件 / 精通　今日輪換｜日常週常打卡｜Prime 缺件｜裝備精通",
    ),
    "timers.name_coda": ("终幕武器", "Coda Weapons", "勾瘩體武器"),
    "timers.name_baro": ("虚空商人", "Void Trader", "虛空商人"),
    "steel_shop.teacher_track": ("《{name}》曲目", "{name}", "《{name}》曲目"),
    "valence.steps.one": (
        "｜到满值还需 {v1} 次融合（用同数值材料）",
        "｜{v1} more fusion to the cap (using materials of equal value)",
        "｜距離上限還需融合 {v1} 次（使用相同數值的素材）",
    ),
    "valence.total_steps.one": (
        "◆ 共需：{v1} 次融合（用同数值材料；材料数值越高可少几次）",
        "◆ Total needed: {v1} fusion (using material of equal value)",
        "◆ 共需融合 {v1} 次（使用相同數值的素材；數值較高的素材可減少次數）",
    ),
}
_FIELD = re.compile(r"[a-z][a-z_0-9]*")


def fields(template: str) -> frozenset[str]:
    if not isinstance(template, str) or not template.strip():
        raise ValueError("template")
    names = set()
    for _, name, format_spec, conversion in Formatter().parse(template):
        if name is None:
            continue
        if not _FIELD.fullmatch(name) or format_spec or conversion:
            raise ValueError(name)
        names.add(name)
    return frozenset(names)


_TC_HELP_ROWS = {
    "most_used": (
        "timers",
        "fissures",
        "bounty",
        "wm",
        "damage",
        "analysis",
        "ranges",
        "riventraits",
        "splice",
    ),
    "daily": ("cetus", "sortie", "arbitration", "alerts", "nightwave"),
    "weekly": (
        "archimedea",
        "descendia",
        "incursions",
        "rotations",
        "natahgasa_shop",
        "construction",
    ),
    "shops": ("voidtrader", "dailydeals", "weekly_shops", "primevault"),
    "market": ("trend", "rank", "wr", "unrolled", "disposition"),
    "relics": ("relic", "parts", "farm", "drops_wfplan", "ducats"),
    "damage": ("scan", "scandamage", "loadoutrecommend", "valence"),
    "info": ("news", "player_daily", "wiki", "subscribe", "subscribe_help"),
}
_TC_BUILTIN_HELP_ROWS = frozenset({"natahgasa_shop", "drops_wfplan", "player_daily"})
_TC_HELP_NOTE_IDS = {
    "damage": ("damage_modifiers", "damage_modes"),
    "info": ("status", "admin", "policy", "digest", "hours", "platform", "cancel"),
}
ADMIN_WORDS = (
    "platform",
    "enable",
    "disable",
    "status",
    "disablecmd",
    "enablecmd",
    "disabled",
    "alias",
    "digest",
)
ADMIN_ALIAS_OPERATIONS = ("add", "remove", "list")
TC_ADMIN_WORDS = ADMIN_WORDS

_TC_ONLY_MESSAGES = {
    *("help.topic." + topic for topic in _TC_HELP_ROWS),
    *(
        "help.row." + row
        for rows in _TC_HELP_ROWS.values()
        for row in rows
        if row not in _TC_BUILTIN_HELP_ROWS
    ),
    *("help.note." + note for notes in _TC_HELP_NOTE_IDS.values() for note in notes),
    *("admin.tc_word." + word for word in ADMIN_WORDS),
}

_FIELDS = {key: fields(zh) for key, (zh, en) in _MESSAGES.items()}
_FIELDS.update(dict.fromkeys(_TC_ONLY_MESSAGES, frozenset()))
_PACK_REQUIRED_FIELDS = frozenset(_FIELDS) - {"help.row.rank"}
_FIELDS.update({key: fields(zh) for key, (zh, _, _) in _BUILTIN_MESSAGES.items()})
_FIELDS.update(
    ("admin.word." + word, frozenset()) for word in (*ADMIN_WORDS, *ADMIN_ALIAS_OPERATIONS)
)
if any(fields(en) != _FIELDS[key] for key, (_, en) in _MESSAGES.items()) or any(
    fields(en) != _FIELDS[key] or fields(tc) != _FIELDS[key]
    for key, (_, en, tc) in _BUILTIN_MESSAGES.items()
):
    raise ValueError("built-in template fields")


def validate_messages(messages, *, protocol=2, spec=None, legacy_tc=False):
    legacy_layout = spec is None or spec.formatting.layout == "traditional-chinese"
    required = _PACK_REQUIRED_FIELDS
    if legacy_tc:
        # 已发行的首版繁中包早于双列帮助和新版轮换说明。
        required = required - _TC_ONLY_MESSAGES - {"cycles.cambion_night"}
    if protocol == 3 and not legacy_layout:
        required = (
            required
            - _TC_ONLY_MESSAGES
            - {
                "help.tc_note",
                "font.tc_missing",
                "font.tc_invalid",
                "font.tc_coverage",
            }
        )
    for key, value in messages.items():
        expected = (
            frozenset({"vendor"}) if legacy_tc and key == "coda.vendor_note" else _FIELDS.get(key)
        )
        if expected is None or fields(value) != expected:
            raise ValueError(key)
        if key.startswith("help.row.") and (
            value.count("　") != 1 or not all(part.strip() for part in value.split("　"))
        ):
            raise ValueError(key)
    return MappingProxyType(messages), frozenset(required - messages.keys())


def ui(message_id: str, locale=None, **args) -> str:
    expected = _FIELDS[message_id]
    if args.keys() != expected:
        raise ValueError((message_id, expected, args.keys()))
    spec = i18n.locale_spec(locale)
    view = i18n.locale_view(spec.id)
    while view:
        if message_id in view.messages:
            return view.messages[message_id].format_map(args)
        view = i18n.registry().views.get(view.spec.ui_fallback)
    if message_id in _BUILTIN_MESSAGES:
        zh, en, tc = _BUILTIN_MESSAGES[message_id]
        return (
            zh if spec.id == "zh" else tc if spec.formatting.layout == "traditional-chinese" else en
        ).format_map(args)
    return _MESSAGES[message_id][spec.id != "zh"].format_map(args)


def tc_help_topics():
    """读取繁中帮助卡的分组、两列指令行和注脚。"""
    titles = {topic: ui(f"help.topic.{topic}") for topic in _TC_HELP_ROWS}

    def _row_pair(row: str) -> tuple[str, str]:
        left, right = ui(f"help.row.{row}").split("　", 1)
        if row == "weekly_shops" and "娜塔咖薩" not in left and "娜塔喀萨" not in left:
            left = left + " / 娜塔咖薩"
        return left, right

    topics = {
        titles[topic]: [_row_pair(row) for row in rows] for topic, rows in _TC_HELP_ROWS.items()
    }
    notes = {
        "": [ui("help.tc_note")],
        titles["damage"]: [
            ui(key).removeprefix("· ").replace("　", "：", 1)
            for key in (
                "damage.help.target_default",
                "damage.help.target_ranking",
                "damage.help.target_overrides",
            )
        ],
    }
    for topic, keys in _TC_HELP_NOTE_IDS.items():
        notes.setdefault(titles[topic], []).extend(
            ui("damage.help.engine_equipment")
            if key == "damage_modifiers"
            else ui("help.note." + key)
            for key in keys
        )
    return topics, notes


def localized_help_topics():
    if i18n.uses_tc_pack() and "help.topic.most_used" in i18n.locale_view().messages:
        return tc_help_topics()
    from .parser import COMMAND_GROUPS

    commands = i18n.localized_commands()
    topics = {}
    for group in COMMAND_GROUPS:
        rows = [
            (" / ".join(row.aliases), row.summary)
            for row in commands.values()
            if row.group == group
        ]
        if rows:
            topics[ui("help.group." + group)] = rows
    return topics, {}
