"""Localized editor hints and the stack caps of the measured engine build."""

from . import engine_scope

_ROOT = "/Lotus/Upgrades/CosmeticEnhancers/"
# First whole number of energy points, shield blocks or casts that caps
# the bonus. Rounding the displayed percentages first breaks R0 and R4.
_LIMITS = {
    "Offensive/MultishotForMaxEnergy": (286, 429, 572, 715, 858, 1000),
    "Offensive/MeleeDamageForActiveShields": (84, 42, 28, 21, 17, 14),
    "Offensive/CorrosiveMeleePerAbilityCast": (24, 12, 8, 6, 5, 4),
}

_NOTES = {
    "Offensive/DamageForBonusArmour": (
        "按战甲超过 1,000 的护甲计算，最多计 500 点。",
        "依戰甲超過 1,000 的護甲計算，最多計 500 點。",
        "Uses Warframe armor above 1,000, up to 500 extra points.",
    ),
    "Offensive/MultishotForMaxEnergy": (
        "按最大能量计算，假设能量保持在 90% 以上。设为 0 可关闭加成。",
        "依最大能量計算，假設能量維持在 90% 以上。設為 0 可關閉加成。",
        "Uses maximum energy and assumes at least 90% energy. Set stacks to 0 to disable.",
    ),
    "Zariman/PrimaryOnAbilityReloadSpeed": (
        "施放技能后加快装填，持续 5 秒。默认不施放，选满层或填写覆盖率试算。",
        "施放技能後加快裝填，持續 5 秒。預設不施放，可選滿層或輸入覆蓋率試算。",
        "Faster reload for 5s after casting. No casts by default. Use Max or set uptime.",
    ),
    "Zariman/SecondaryOnRollCritChanceOnHeadshot": (
        "翻滚后 4 秒内提高弱点暴击率。默认不翻滚，选满层或填写覆盖率试算。",
        "翻滾後 4 秒內提高弱點暴擊率。預設不翻滾，可選滿層或輸入覆蓋率試算。",
        "Extra weak point crit chance for 4s after rolling. No rolls by default. Use Max or set uptime.",
    ),
    "Offensive/LongbowDamageOnHeadshot": (
        "弱点命中强化下一发。自动按爆头率估算，与膛线分开计算。",
        "弱點命中強化下一發。自動依爆頭率估算，與膛線分開計算。",
        "Weak point hits boost the next shot. Auto uses the headshot rate, separately from Serration.",
    ),
    "Offensive/SecondaryExtraDamagePerFreezeStack": (
        "自动读取目标的冰冻层数，最多 10 层。增伤与膛线同区。",
        "自動讀取目標的冰凍層數，最多 10 層。增傷與膛線相加。",
        "Auto uses up to 10 Cold stacks on the target. The bonus adds to base damage mods.",
    ),
    "Offensive/MultishotForCombo": (
        "切换到次要武器后按消耗的连击倍率加成，持续 30 秒。默认不切换。",
        "切換至次要武器後依消耗的連擊倍率加成，持續 30 秒。預設不切換。",
        "Spending melee combo when switching to a secondary grants a 30s buff. No swap by default.",
    ),
    "Zariman/SecondaryOnOvershieldCritChance": (
        "自动跟随战甲的过载护盾状态。",
        "自動跟隨戰甲的超載護盾狀態。",
        "Auto follows the Warframe's overshield state.",
    ),
    "Offensive/MeleeDamageForActiveShields": (
        "当前护盾每满 200 点计 1 层。未模拟过载护盾的半额收益。",
        "目前護盾每滿 200 點計 1 層。未模擬超載護盾的半額加成。",
        "One stack per 200 current shields. Half credit for overshields is not modeled.",
    ),
    "Offensive/CorrosiveMeleePerAbilityCast": (
        "每次施放技能增加近战腐蚀伤害，持续 25 秒，最多 +240%。默认不施放。",
        "每次施放技能增加近戰腐蝕傷害，持續 25 秒，最多 +240%。預設不施放。",
        "Each cast adds Corrosive melee damage for 25s, up to +240%. No casts by default.",
    ),
    "Utility/FreezeEnemiesOnRoll": (
        "自动按目标的实际冻结状态计算。未模拟翻滚施加冰冻。",
        "自動依目標的實際凍結狀態計算。未模擬翻滾施加冰凍。",
        "Auto checks whether the target is frozen. Cold from rolling is not simulated.",
    ),
}


def caps(cat, index, engine):
    if not engine_scope.measured(engine):
        return None
    path = cat.paths[index]
    if path.startswith(_ROOT) and cat.book["items"][index][2] == 5:
        return _LIMITS.get(path.removeprefix(_ROOT))
    return None


def controls(cat, lang, engine):
    result = {}
    column = {"zh": 0, "tc": 1, "en": 2}.get(lang, 0)
    measured = engine_scope.measured(engine)
    for key, source in cat.arcane_controls.items():
        index = int(key)
        row = dict(source)
        if limits := caps(cat, index, engine):
            row["byRank"] = list(limits)
        path = cat.paths[index]
        notes = _NOTES.get(path.removeprefix(_ROOT)) if path.startswith(_ROOT) else None
        if measured and notes:
            row["note"] = notes[column]
        elif column:
            # Unknown engines may send a Chinese-only note. Keep the numeric controls.
            row["note"] = ""
        result[key] = row
    return result
