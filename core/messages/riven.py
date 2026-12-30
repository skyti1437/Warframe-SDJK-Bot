"""紫卡交易、区间与详情。"""


def messages() -> dict[str, tuple[str, str]]:
    return {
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
        "riven.starting_bid": ("∞（起拍价 {value_1}p）", "∞ (starting {value_1}p)"),
        "riven.rank_ratio": ("{rank}/{rank_max}级", "Rank {rank}/{rank_max}"),
        "riven.rerolls": ("洗数", "Rerolls"),
        "riven.buyout_column": ("\u3000一口价", "\u3000Buyout"),
        "riven.seller_columns": ("\u3000卖家\u3000信誉", "\u3000Seller\u3000Rep"),
        "riven.listed_age": ("\u3000上架{value_1}", "\u3000Listed {value_1}"),
        "riven.stats_legend": (
            "※ ▲正面词条（同色）· ▼负面词条（红色）",
            "※ ▲Positive stats (same color) · ▼Negative stats (red)",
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
        "riven.market_source": ("warframe.market 紫卡", "warframe.market Rivens"),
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
        "riven.weapon_not_found": (
            "未找到紫卡武器「{weapon}」",
            'Riven weapon not found: "{weapon}"',
        ),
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
        "riven.fuzzy_note": (
            "※ 「{raw}」按「{matched}」查询",
            '※ "{raw}" was checked as "{matched}"',
        ),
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
        "riven.auctions_card_title": ("紫卡拍卖", "Riven Auctions"),
        "riven.veiled_wm_title": (
            "未开紫卡 · warframe.market",
            "Unrevealed Rivens · warframe.market",
        ),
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
        "riven.veiled_prices_title": (
            "未开紫卡 · 各类别行情",
            "Unrevealed Rivens · Prices by Type",
        ),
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
        "riven.ocr.upgrade_preview": (
            "这是紫卡强化预览界面。请提供只显示一组数值的卡面，或手填目标强化等级与完整词条。",
            "This is a Riven upgrade preview. Send a card showing one set of values, or enter the target rank and all traits manually.",
        ),
        "riven.ocr.image_download": (
            "⚠️ 图片下载失败，请重发一次截图",
            "⚠️ Image download failed, please resend the screenshot",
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
        "riven.disposition.old_disposition_no_data": (
            "◆ 原倾向：无数据",
            "◆ Old disposition: no data",
        ),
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
        "riven.loadout.variant_name_pair": ("{zh_name} | {en_name}", "{en_name} | {zh_name}"),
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
            "※ 使用{splicer}时，每张卡最多 1 项融合词条",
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
        "riven.ocr.rank_traits_conflict": (
            "词条数值与可行的强化等级不一致。请核对底部亮点、容量和词条数值，旧卡可补已知来源倾向。",
            "The trait values disagree with the possible ranks. Check the lit pips, drain and traits, or supply the known original disposition.",
        ),
        "riven.mode.incarnon_cycle": ("{incarnon}循环", "{incarnon} cycle"),
        "riven.mode.index": ("模式 {index}", "Mode {index}"),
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
        "riven.source.unparsed_trait": (
            "疑似词条未解析：{line}",
            "Possible unparsed trait: {line}",
        ),
        "riven.source.missing_value": ("无数值：{line}", "Missing value: {line}"),
        "riven.source.invalid_value": ("数值读不出：{line}", "Could not read the value: {line}"),
        "riven.sale.unknown_trait": ("未确认", "Unconfirmed"),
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
    }
