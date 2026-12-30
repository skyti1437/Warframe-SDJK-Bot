"""外接计算服务状态与操作提示。"""


def messages() -> dict[str, tuple[str, str]]:
    return {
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
        "engine.combat_condition_lines.elemental_armor_strip": (
            "元素剥甲",
            "Elemental armor strip",
        ),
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
        "engine.fixed_reply.rank_2": (
            "· {label} {name} · {rank} 级",
            "· {label} {name} · Rank {rank}",
        ),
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
        "engine.validate_portable_context.armor_strip_fraction": (
            "剥甲比例",
            "Armor strip fraction",
        ),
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
        "engine.weapon_panel_lines.multishot": (
            " · 多重射击 {multishot}",
            " · Multishot {multishot}",
        ),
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
        "engine.fixed_reply.target": (
            "· {target} Lv{level} · {difficulty} · {hit} · {defense}",
            "· {target} Lv{level} · {difficulty} · {hit} · {defense}",
        ),
        "engine.ensure_portable.invalid_runtime": (
            "独立引擎运行包无效",
            "The standalone engine runtime is invalid",
        ),
        "engine.ensure_running.manager_closing": (
            "伤害引擎管理器正在关闭",
            "The damage engine manager is shutting down",
        ),
    }
