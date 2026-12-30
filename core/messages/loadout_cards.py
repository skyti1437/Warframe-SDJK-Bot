"""配装结果卡的标签和说明。"""


def messages() -> dict[str, tuple[str, str]]:
    return {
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
        "damage.card_lines.heat_stacks_expire": (
            "（层数分别到期）",
            " (stacks expire individually)",
        ),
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
    }
