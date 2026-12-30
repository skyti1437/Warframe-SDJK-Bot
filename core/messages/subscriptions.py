"""订阅、推送与通知。"""


def messages() -> dict[str, tuple[str, str]]:
    return {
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
        "subscription.window.overnight": (
            "{start}:00-次日{end}:00",
            "{start}:00-{end}:00 next day",
        ),
        "subscription.duration.first_limit": (
            "{hours} 小时内命中 {hits} 次即取消（先到为准）",
            "cancels after {hits} hits within {hours} hours (whichever comes first)",
        ),
        "subscription.duration.hits": ("命中 {hits} 次后取消", "cancels after {hits} hits"),
        "subscription.created_title": ("订阅成功（蹲）", "Subscribed (Watch)"),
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
        "subscription.empty_group": (
            "本群蹲订阅为空",
            "This group's watch subscriptions are empty",
        ),
        "subscription.empty_own": (
            "你在本群发起的蹲订阅为空（他人发起的订阅需群管理员取消）",
            "Your watch subscriptions are empty (subscriptions made by others need a group admin to cancel)",
        ),
        "subscription.empty_fix": (
            "无需取消；要订阅请发「蹲 类型」，发送「蹲 帮助」查看说明",
            'Nothing to cancel; to subscribe send "subscribe <type>", or "subscribe help" for details',
        ),
        "subscription.cancel_choose_title": (
            "请选择要取消的订阅",
            "Choose a subscription to cancel",
        ),
        "subscription.cancel_choose_row": (
            "· {command} {event} {rule}",
            "· {command} {event} {rule}",
        ),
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
        "subscription.event_help": (
            "【蹲 {event}】{desc}{example}",
            "[Watch {event}] {desc}{example}",
        ),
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
        "subscription.arbi_no_filter": (
            "没有识别到仲裁筛选条件",
            "No arbitration filters recognized",
        ),
        "subscription.arbi_no_filter_fix": (
            "请检查任务类型或评级",
            "Check the mission type or rating",
        ),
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
        "subscription.event_desc.duviri": (
            "双衍王境螺旋（情绪）轮换",
            "Duviri Spiral (mood) rotates",
        ),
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
        "subscription.event_desc.events": (
            "限时活动开始 / 结束",
            "Limited-time event starts / ends",
        ),
        "subscription.event_desc.calendar": ("1999 日历换季时提醒", "1999 Calendar: new season"),
        "subscription.event_desc.incarnon": (
            "本周灵化轮换（钢铁回廊 9 周循环，周一 00:00 UTC）",
            "Weekly Incarnon rotation (Steel Path Circuit, 9-week cycle, Monday 00:00 UTC)",
        ),
        "subscription.event_desc.tenet": (
            "信条武器库存与元素加成（每 96 小时）",
            "Ergo Tenet weapon stock and element bonuses (every 96 hours)",
        ),
        "subscription.event_desc.coda": (
            "终幕武器批次轮换（A/B 两批每 96 小时）",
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
        "push.vault_rotated": (
            "💠 Prime 宝库轮换：{names}",
            "💠 Prime Resurgence rotation: {names}",
        ),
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
        "push.deal_row": (
            "{item}：{price}p （库存{stock}）",
            "{item}: {price}p ({stock} in stock)",
        ),
        "push.deal_message": ("🏷️ 达沃每日特惠：\n{rows}", "🏷️ Darvo's Daily Deal:\n{rows}"),
    }
