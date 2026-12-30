"""识图、识别质量与人机确认。"""


def messages() -> dict[str, tuple[str, str]]:
    return {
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
        "scan.card_lines.all_comparable_items_match": (
            "可比项目吻合",
            "all comparable items match",
        ),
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
        "scan.card_lines.similar_weapons": (
            "※ 近似武器：{value_1}",
            "※ Similar weapons: {value_1}",
        ),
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
        "scan.partial_scan_reply.slot_equipment_ranks": (
            "逐槽装备与等级",
            "Slot equipment and ranks",
        ),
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
        "scan.rank.capacity_rank_max": (
            "{capacity}→{rank}/{maximum}",
            "{capacity}→{rank}/{maximum}",
        ),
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
        "scan.quality.unknown_mod": (
            "有 MOD 名称未能识别",
            "Some mod names could not be recognized",
        ),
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
        "scan.note.rank_above_max": (
            "豆数超过该卡等级上限",
            "Pip count exceeds this card's max rank",
        ),
        "scan.note.rank_ambiguous": (
            "辅助槽容量存在多个等级解，未取得独立豆子证据，等级未确定",
            "The auxiliary slot capacity has several rank solutions and no independent pip evidence was found; rank undetermined",
        ),
        "scan.note.weapon_unread": ("没读到武器名", "Weapon name was not read"),
        "scan.note.total_unread": (
            "⚠ 面板总伤没读到，伤害行无法交叉验证 —— 数字可能有误，请自行核对",
            "⚠ The panel total damage was not read, so damage rows cannot be cross-checked; numbers may be wrong, please verify yourself",
        ),
        "scan.observation.unread": ("空", "empty"),
    }
