"""紫卡分析、组合和词条。"""


def messages() -> dict[str, tuple[str, str]]:
    return {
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
        "riven.splice.riven_splicer_recipes": ("裂罅融合器配方", "Riven Splicer Recipes"),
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
        "riven.analysis.raw_recognition_structure": (
            "原始识别结构：",
            "Raw recognition structure: ",
        ),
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
        "riven.analysis.within_variation": ("差异不明显", "Within variation"),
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
            "※ {splicer}配方见英文 Wiki「Riven Mods · Splicing」",
            '※ Source: English wiki "Riven Mods · Splicing" ({splicer})',
        ),
        "riven.splice.recipe_title_stat": (
            "紫卡融合配方：{stat}",
            "Riven Splicing Recipes: {stat}",
        ),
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
        "riven.traits.add_2_1_or_overguard": (
            "可加「2+1-」「超宏」，",
            ' Add "2+1-" or "overguard".',
        ),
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
        "riven.traits.roll_eligibility_unconfirmed": (
            "可洗资格待确认",
            "Roll eligibility unconfirmed",
        ),
        "riven.traits.enter_2_or_3_bonuses_and_at": (
            "请填完整的 2 或 3 条正面和至多 1 条负面",
            "Enter 2 or 3 bonuses and at most 1 malus",
        ),
        "riven.traits.metres": (" 米", " m"),
        "riven.traits.seconds": (" 秒", " s"),
        "riven.traits.element_build": ("{element}套", "{element}"),
        "riven.analysis.stats_positive": ("◆ 词条（{positive} 正", "◆ Stats ({positive} pos"),
        "riven.analysis.stats_negative": (" {negative} 负", " {negative} neg"),
        "riven.analysis.stats_hidden": ("，{hidden} 条未揭示）", ", {hidden} unrevealed)"),
        "riven.splice.reason_hidden_stats": (
            "有未揭示的「？？？」词条",
            'has unrevealed "???" stats',
        ),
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
        "riven.splice.reason_unknown_weapon_class": (
            "武器类别未确定",
            "weapon class not determined",
        ),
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
        "riven.splice.reason_invalid_counts": (
            "正负条数不合法",
            "invalid positive/negative counts",
        ),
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
        "riven.splice.reason_invalid_disposition": (
            "倾向参数不合法",
            "invalid disposition parameter",
        ),
    }
