"""扩展卡的显示契约。插件、工坊、三语离线示例和打包工具共用。"""

from __future__ import annotations

from dataclasses import dataclass

Names = tuple[str, str, str]


@dataclass(frozen=True)
class Card:
    title: Names
    columns: tuple[str, ...]
    groups: tuple[str, ...] = ()
    # 保留原页时，序号、卖家、日程和清单永远沿用宿主的顺序。
    fixed: bool = False


SETS = {
    "vendors": {
        "acrichis": Card(("言录使", "Acrithis", "Acrithis"), ("offer", "price")),
        "tenet": Card(("信条", "教條", "Tenet"), ("weapon", "element", "bonus")),
        "coda": Card(("终幕", "勾瘩體", "Coda"), ("weapon", "element", "bonus")),
        "incarnon": Card(("灵化轮换", "靈化輪替", "Incarnon"), ("weapon", "variants")),
        "voidtrader": Card(
            ("虚空商人", "虛空商人", "Baro Ki'Teer"),
            ("section", "offer", "ducats", "credits"),
            ("section",),
        ),
        "steelpath": Card(
            ("钢铁精华", "鋼韌精華", "Steel Essence"), ("section", "offer", "costs"), ("section",)
        ),
        "slivershop": Card(
            ("裂罅碎块", "裂罅 MOD 碎片", "Riven Slivers"), ("offer", "costs", "limit")
        ),
        "primevault": Card(
            ("Prime 重生", "Prime 重生", "Prime Resurgence"),
            ("section", "offer", "costs"),
            ("section",),
        ),
        "clanrewards": Card(
            ("氏族奖励", "氏族獎勵", "Clan rewards"), ("section", "points", "reward"), ("section",)
        ),
        "dailydeals": Card(
            ("每日特惠", "每日特惠", "Daily deals"),
            ("offer", "sale", "original", "stock", "remaining"),
        ),
        "flashsales": Card(
            ("在售礼包", "在售禮包", "Featured bundles"), ("offer", "duration"), fixed=True
        ),
    },
    "missions": {
        "bounty": Card(
            ("赏金任务", "賞金任務", "Syndicate Bounties"),
            ("name", "mission", "level", "tags", "reward"),
            fixed=True,
        ),
        "deeparchimedea": Card(
            ("深层科研", "深度探研", "Deep Archimedea"),
            ("mission", "faction", "deviation", "risk", "additional"),
            fixed=True,
        ),
        "temporalarchimedea": Card(
            ("时光科研", "時空探研", "Temporal Archimedea"),
            ("mission", "faction", "deviation", "risk", "additional"),
            fixed=True,
        ),
        "events": Card(
            ("进行中的活动", "進行中的活動", "Events"),
            ("name", "node", "remaining", "progress", "description", "reward"),
        ),
        "news": Card(("最近新闻", "最新消息", "News"), ("name", "language", "link"), fixed=True),
        "cetus": Card(
            ("平原时间", "開放世界週期", "World cycles"),
            ("name", "phase", "remaining", "materials"),
        ),
        "voidstorms": Card(
            ("虚空风暴", "虛空風暴", "Void Storms"),
            ("era", "node", "mission", "remaining"),
            ("era", "mission"),
        ),
        "sortie": Card(
            ("突击", "突擊", "Sortie"), ("stage", "node", "mission", "modifier"), fixed=True
        ),
        "archon": Card(
            ("执刑官猎杀", "執政官狩獵", "Archon Hunt"),
            ("stage", "node", "mission", "level", "modifier"),
            fixed=True,
        ),
        "alerts": Card(
            ("警报", "警報", "Alerts"),
            ("description", "node", "mission", "level", "reward", "remaining"),
        ),
        "incursions": Card(
            ("钢铁侵袭", "鋼韌之道侵襲", "Steel Path Incursions"),
            ("mission", "node", "faction", "level"),
            ("faction", "mission"),
        ),
        "invasions": Card(
            ("入侵", "入侵", "Invasions"), ("matchup", "progress", "reward"), fixed=True
        ),
        "descendia": Card(
            ("沉沦之地", "墮落淵獄", "Descendia"), ("floor", "mission", "objective"), fixed=True
        ),
        "arbitration": Card(
            ("仲裁排期", "仲裁排程", "Arbitrations"),
            ("time", "node", "mission", "faction", "rating"),
            fixed=True,
        ),
        "arbtable": Card(
            ("仲裁时间表", "仲裁時間表", "Arbitration timetable"),
            ("time", "node", "planet", "mission", "faction", "rating"),
            fixed=True,
        ),
        "synthtargets": Card(("结合仪式", "結合儀式", "Synthesis"), ("target", "node", "activity")),
        "nightwave": Card(
            ("午夜电波", "午夜電波", "Nightwave"),
            ("section", "name", "standing", "tags", "remaining", "description"),
            ("section",),
        ),
        "conclave": Card(
            ("武形秘仪", "武形秘儀", "Conclave"), ("section", "mode", "objective"), ("section",)
        ),
        "calendar": Card(
            ("1999 日历", "1999 日曆", "1999 Calendar"), ("date", "name", "details"), ("date",)
        ),
        "construction": Card(
            ("建造进度", "建造進度", "Construction"), ("name", "faction", "progress", "event")
        ),
    },
    "player": {
        "openrelic": Card(
            ("开核桃建议", "開啟遺物建議", "Crack Relics Tips"),
            ("section", "era", "mission", "node", "faction", "tags", "remaining"),
            ("section",),
            True,
        ),
        "mastery": Card(
            ("精通进度", "精通進度", "Mastery log"), ("name", "section", "progress"), fixed=True
        ),
        "relic": Card(
            ("遗物奖励", "遺物獎勵", "Relic rewards"),
            ("rarity", "reward", "ducats", "platinum", "ratio", "chance"),
            ("rarity",),
        ),
        "parts": Card(
            ("部件出处", "部件出處", "Part sources"), ("relic_name", "slot", "status"), ("status",)
        ),
        "farm": Card(
            ("刷取规划", "刷取規劃", "Farming plan"),
            ("part", "relic_name", "slot", "status"),
            fixed=True,
        ),
        "wfplan": Card(
            ("遗物远征", "遺物遠征", "Expedition"),
            ("round", "relic_name", "grade", "traces", "chance"),
            fixed=True,
        ),
        "drops": Card(
            ("掉落查询", "掉落查詢", "Drops"),
            ("section", "source", "acquisition"),
            ("section",),
            True,
        ),
        "foundry": Card(("缺件", "缺件", "Missing parts"), ("part", "owned"), fixed=True),
        "today": Card(("今日摘要", "今日摘要", "Today"), ("name", "time"), fixed=True),
        "checklist": Card(
            ("日常与周常", "日常與週常", "Checklist"),
            ("section", "name", "progress"),
            ("section",),
            True,
        ),
    },
    "exchange": {
        "ducats": Card(
            ("杜卡德排行", "杜卡德排行", "Ducat ranking"),
            ("number", "part", "ducats", "platinum", "ratio"),
            fixed=True,
        ),
        "rank": Card(
            ("价格排行", "價格排行", "Price ranking"),
            ("name", "price", "low", "high", "previous"),
            fixed=True,
        ),
        "wr": Card(
            ("紫卡挂单", "紫卡掛單", "Riven orders"),
            ("price", "seller", "reputation", "status", "details", "attributes", "age"),
            fixed=True,
        ),
        "rm": Card(
            ("紫卡比价", "紫卡比價", "Riven comparison"),
            ("price", "seller", "reputation", "status", "details", "attributes", "age"),
            fixed=True,
        ),
        "xh": Card(
            ("玄骸挂单", "玄骸掛單", "Lich orders"),
            ("price", "element", "bonus", "status", "reputation", "ephemera", "seller"),
            fixed=True,
        ),
    },
}
CARDS = {key: spec for group in SETS.values() for key, spec in group.items()}

EXTRA_LABELS = {
    "language": ("原文语言", "原文語言", "Original language"),
    "link": ("公告地址", "公告連結", "Address"),
    "deviation": ("偏差", "偏差", "Deviation"),
    "risk": ("风险", "風險", "Risk"),
    "additional": ("硬化额外风险", "精英額外風險", "Extra Elite risks"),
    "materials": ("材料", "材料", "Materials"),
    "weapon": ("武器", "武器", "Weapon"),
    "element": ("元素", "元素", "Element"),
    "bonus": ("加成", "加成", "Bonus"),
    "variants": ("适用变体", "適用變體", "Variants"),
    "ducats": ("杜卡德", "杜卡德", "Ducats"),
    "credits": ("现金", "現金", "Credits"),
    "points": ("积分", "積分", "Points"),
    "reward": ("奖励", "獎勵", "Reward"),
    "sale": ("折后", "折後", "Sale"),
    "original": ("原价", "原價", "List price"),
    "stock": ("余量", "餘量", "Stock"),
    "duration": ("期限", "期限", "Duration"),
    "stage": ("阶段", "階段", "Stage"),
    "modifier": ("限制", "限制", "Modifier"),
    "level": ("等级", "等級", "Level"),
    "matchup": ("参战双方", "參戰雙方", "Matchup"),
    "floor": ("层数", "層數", "Floor"),
    "progress": ("进度", "進度", "Progress"),
    "objective": ("目标", "目標", "Objective"),
    "time": ("时间", "時間", "Time"),
    "rating": ("评级", "評級", "Tier"),
    "target": ("目标", "目標", "Target"),
    "activity": ("类型与派系", "類型與派系", "Mission & faction"),
    "standing": ("声望", "聲望", "Standing"),
    "mode": ("模式", "模式", "Mode"),
    "date": ("日期", "日期", "Date"),
    "event": ("事件", "事件", "Event"),
    "rarity": ("稀有度", "稀有度", "Rarity"),
    "platinum": ("白金", "白金", "Platinum"),
    "ratio": ("杜/p", "杜/p", "Ducats/p"),
    "chance": ("概率", "機率", "Chance"),
    "relic_name": ("遗物", "遺物", "Relic"),
    "slot": ("槽位", "槽位", "Slot"),
    "part": ("部件", "部件", "Part"),
    "round": ("轮次", "輪次", "Round"),
    "grade": ("精炼", "精煉", "Grade"),
    "traces": ("光体", "光體", "Traces"),
    "source": ("来源", "來源", "Source"),
    "acquisition": ("获取方式", "取得方式", "Acquisition"),
    "owned": ("已有 / 需要", "已有 / 需要", "Have / Need"),
    "low": ("最低", "最低", "Low"),
    "high": ("最高", "最高", "High"),
    "previous": ("上期中位", "上期中位", "Last median"),
    "attributes": ("词条", "詞條", "Stats"),
    "age": ("上架时长", "上架時間", "Listed"),
    "ephemera": ("幻纹", "幻紋", "Ephemera"),
}
