"""Presentation labels for the standalone planner. Never rewrite arbitrary input."""

from dataclasses import dataclass

# Order is the same as the planner's cost table, independent of display locale.
_GRADES = {
    "完整": ("Intact", "完整"),
    "优良": ("Exceptional", "優良"),
    "无瑕": ("Flawless", "無瑕"),
    "光辉": ("Radiant", "光輝"),
}
_TIERS = {
    "古纪": ("Lith", "古紀"),
    "前纪": ("Meso", "前紀"),
    "中纪": ("Neo", "中紀"),
    "后纪": ("Axi", "後紀"),
    "全能": ("Omnia", "全紀"),
}
_STATES = {
    "disabled": ("Not enabled", "未開啟"),
    "idle": ("Not checked", "尚未查詢"),
    "ok": ("Available", "已讀取"),
    "empty": ("No matches", "暫無符合條件的結果"),
    "limited": ("Rate limited, try later", "服務限流，請稍後再試"),
    "busy": ("Busy, try later", "查詢繁忙"),
    "unavailable": ("Temporarily unavailable", "暫時無法使用"),
    "invalid": ("Unexpected data", "來源資料異常"),
    "stale": ("Snapshot expired", "資料已過期"),
    "closed": ("Stopped", "已停止"),
}
# These are the finite names of Prime components in the bundled catalog.
_TC_PART = str.maketrans(
    "圆盘壳蓝图头经库项护镖机体枪统连链锤带饰", "圓盤殼藍圖頭經庫項護鏢機體槍統連鏈錘帶飾"
)


def english_part(slug: str) -> str:
    return slug.split("_prime_", 1)[1].replace("_", " ").title()


def tc_part(name: str) -> str:
    return name.translate(_TC_PART)


def normalize_tier(name: str) -> str:
    for key, (_, tc) in _TIERS.items():
        if name.startswith(tc):
            return key + name[len(tc) :]
    return name


@dataclass(frozen=True, slots=True)
class Language:
    code: str = "zh"

    def __call__(self, zh: str, en: str, tc: str) -> str:
        return en if self.code == "en" else tc if self.code == "tc" else zh

    def target(self, item):
        return item["name"] if self.code == "zh" else item["en"]

    def part(self, item, index):
        name = item["parts"][index]
        return self(name, english_part(item["slugs"][index]), tc_part(name))

    def tier(self, key):
        return self(key, *_TIERS[key])

    def relic(self, label):
        return self.tier(label[:2]) + (" " if self.code == "en" else "") + label[2:]

    def grade(self, name):
        return self(name, *_GRADES[name])

    def rarity(self, rank):
        return self(("铜", "银", "金")[rank], ("C", "U", "R")[rank], ("銅", "銀", "金")[rank])

    def state(self, key, zh):
        return self(zh, *_STATES[key])

    def location(self, catalog, label):
        # English node names are also usable in a TC client. The reduced package
        # ships no full TC game dictionary or third-party translation service.
        return label if self.code == "zh" else catalog.english.get(label, label)

    def priority(self, item, step, separator):
        parts = []
        for part, rank in zip(step["order"], step["rank"], strict=True):
            title = self.part(item, part)
            rarity = self.rarity(rank)
            parts.append(f"{title} [{rarity}]" if self.code == "en" else f"{title}（{rarity}）")
        return separator.join(parts)

    def prefix(self, prefix):
        return "" if self.code == "en" and prefix == "" else prefix

    def help(self, prefix):
        lead = self.prefix(prefix)
        return self(
            f"""遗物远征 · 每人每轮选一件奖励
{lead}远征 刀哥 4人 6轮 300光体
{lead}远征 Wisp 库存=中纪W1*3 只看=机体
可加 已有=蓝图,系统 或 集齐
可加 裂隙 查价（需管理员开启）
同遗物同精炼，从完整起算。-w 文字 · -t 图片""",
            f"""Relic Expedition · Pick one reward per round
{lead}wfplan Kullervo 4p 6r 300t
{lead}wfplan Wisp stock=NeoW1*3 focus=chassis
p = players, r = rounds, t = Void Traces
Try owned=blueprint,systems or finish
Optional fissures and price need admin opt-in.
Use matching relics and refinement. Start at Intact.
-w text · -t image · C/U/R common, uncommon, rare""",
            f"""遺物遠征 · 每人每輪選一件獎勵
{lead}遠征 Kullervo 4人 6輪 300光體
{lead}遠征 Wisp 庫存=中紀W1*3 只看=機體
可加 已有=藍圖,系統 或 集齊
可加 裂隙 查價（需管理員開啟）
同遺物同精煉，從完整起算。-w 文字 · -t 圖片""",
        )


DEFAULT = Language()
