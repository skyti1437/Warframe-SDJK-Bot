"""遗物纪元、裂隙编号和虚空风暴的适用范围。纯数据，不依赖解析器和视图。"""

# 先锋为遗物纪元，没有对应的 T7 裂隙。仅前四个纪元用于风暴 T 编号。
ERA_NAMES = {
    "Lith": "古纪",
    "Meso": "前纪",
    "Neo": "中纪",
    "Axi": "后纪",
    "Requiem": "安魂",
    "Omnia": "全能",
    "Vanguard": "先锋",
}
ERA_ORDER = {era: i for i, era in enumerate(ERA_NAMES)}
ERA_SLUGS = {cn: era.lower() for era, cn in ERA_NAMES.items()}
TIER_CN = {**ERA_NAMES, **{cn: era for era, cn in ERA_NAMES.items()}}
FISSURE_TIERS = tuple(era for era in ERA_NAMES if era != "Vanguard")
TIER_T_ALIAS = {f"t{i}": era for i, era in enumerate(FISSURE_TIERS, 1)}
VOID_TIERS = {str(i): (era, i) for i, era in enumerate(FISSURE_TIERS, 1)}
STORM_TIERS = {f"T{i}": era for i, era in enumerate(FISSURE_TIERS[:4], 1)}
VOIDSTORM_TIER_CN = {"Void" + key: key for key in STORM_TIERS}
