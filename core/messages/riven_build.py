"""紫卡配装和推荐提示。"""


def messages() -> dict[str, tuple[str, str]]:
    return {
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
        "riven.build.stacks_status_chance": (
            "{status_chance} {chance}",
            "{status_chance} {chance}",
        ),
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
        "riven.build.nearest_enemy_distance": (
            "最近敌人 {distance} 米",
            "Nearest enemy {distance} m",
        ),
        "riven.build.armour_strip": ("剥甲 {fraction}", "Armor strip {fraction}"),
        "riven.build.elemental_armour_strip": (
            "元素剥甲 {fraction}",
            "Elemental armor strip {fraction}",
        ),
    }
