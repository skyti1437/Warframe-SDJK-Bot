"""配装查询、比较和帮助。"""


def messages() -> dict[str, tuple[str, str]]:
    return {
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
        "damage.apply_deployment.archwing_radial_damage": (
            "空战范围伤害",
            "Archwing Radial Damage",
        ),
        "damage.apply_deployment.deployment_archwing_panel": (
            "部署：空战面板",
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
        "damage.apply_panel_overrides.crit_chance": (
            "暴击率+{value_1}%",
            "Crit Chance +{value_1}%",
        ),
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
        "damage.apply_panel_overrides.status_chance": (
            "触发+{value_1}%",
            "Status Chance +{value_1}%",
        ),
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
        "damage.calculate_for_card.incl": (
            "含{rate_label} {fr_pct}%",
            "incl. {rate_label} {fr_pct}%",
        ),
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
        "damage.command.form.alt_fire": ("副开火", "alt fire"),
        "damage.command.form.base": ("基础形态", "base form"),
        "damage.command.form.incarnon": ("灵化", "incarnon"),
        "damage.target.default_faction": ("默认派系", "default faction"),
        "damage.footer.target": ("{faction} {level}级", "{faction} Lv {level}"),
        "damage.footer.against": ("{weapon} 对 {target}", "{weapon} vs {target}"),
        "damage.command.evolution": ("进化 {code}", "evolve {code}"),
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
        "damage.form.uncharged": ("未蓄力", "Uncharged"),
    }
