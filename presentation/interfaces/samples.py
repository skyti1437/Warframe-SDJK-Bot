"""制作与预览仅使用下列匿名的合成样本。"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from .card_catalog import CARDS
from .catalog import LANGS, TITLES, cases_for, label
from .collection_samples import collection_sample
from .model import Sheet, rows_for
from .schema import require


CASES = ("normal", "empty", "long", "30", "60", "90", "late", "missing")
PREVIEW_TC = "SDJKPreviewTC-Regular.otf"


class PreviewFonts:
    """只用于合成样例。真实聊天仍须通过宿主的字形和资产版本核对。"""

    def __init__(self, path, index=0, *, regional=False):
        self.path = Path(path)
        self.index = index
        self.regional = regional

    def for_sample(self, lang):
        return tc_preview() if lang == "tc" and self.regional else self

    @lru_cache(maxsize=32)
    def get(self, _weight, size):
        from PIL import ImageFont

        return ImageFont.truetype(str(self.path), size * 2, index=self.index)


def tc_preview():
    return PreviewFonts(Path(__file__).with_name(PREVIEW_TC))


def sample(route, lang="zh", case="normal"):
    require(
        route in TITLES and lang in LANGS and case in cases_for(route),
        "sample",
        "choice",
    )
    i = LANGS.index(lang)

    def t(a, b, c):
        return (a, b, c)[i]

    name = label(route, lang)
    note = []
    intro = []
    entries = []
    if route in CARDS:
        entries = collection_sample(route, lang, case)
    elif route == "fissures":
        planets = t(
            ["地球", "金星", "木星"], ["地球", "金星", "木星"], ["Earth", "Venus", "Jupiter"]
        )
        eras = t(["古纪", "前纪", "中纪"], ["古紀", "前紀", "中紀"], ["Lith", "Meso", "Neo"])
        names = ["E Prime", "V Prime", "Io", "Everest", "Amalthea", "Ishtar"]
        missions = t(
            ["歼灭", "生存", "防御", "挖掘", "间谍", "破坏"],
            ["殲滅", "生存", "防禦", "挖掘", "間諜", "破壞"],
            ["Exterminate", "Survival", "Defense", "Excavation", "Spy", "Sabotage"],
        )
        for n in range(int(case) if case.isdecimal() else 6):
            k = n % 6
            place = [0, 1, 2, 0, 2, 1][k]
            node = names[k]
            if case == "long" and k == 1:
                node = t(
                    "比邻星域 · 被遗忘的轨道修理设施",
                    "比鄰星域 · 被遺忘的軌道修理設施",
                    "Proxima · Abandoned Orbital Dry Dock",
                )
            if n >= 6:
                node += f" ×{n // 6 + 1}"
            minutes = [7, 17, 12, 23, 15, 32][k] + n // 6
            hard = k in (0, 4)
            entries.append(
                dict(
                    era=eras[k // 2],
                    node=node,
                    mission=missions[k],
                    planet=planets[place],
                    hard=hard,
                    storm=False,
                    tags=label("hard", lang) if hard else "",
                    faction="Grineer" if place == 0 else "Corpus",
                    remaining=str(minutes) + t(" 分", " 分", " min"),
                )
            )
    elif route == "timers":
        for category, values in [
            (
                t("开放世界", "開放世界", "Open worlds"),
                [
                    t("夜灵平野", "夜靈平野", "Plains of Eidolon"),
                    t("奥布山谷", "奧布山谷", "Orb Vallis"),
                    t("双衍王境", "渡域", "Duviri"),
                ],
            ),
            (
                t("限时活动", "限時活動", "Activities"),
                [t("仲裁", "仲裁", "Arbitration"), t("每日突击", "每日突擊", "Sortie")],
            ),
        ]:
            for v in values:
                k = len(entries)
                txt = t(
                    ["夜晚", "温暖", "平静", "生存", "还可挑战"],
                    ["夜晚", "溫暖", "平靜", "生存", "仍可挑戰"],
                    ["Night", "Warm", "Calm", "Survival", "Open"],
                )[k]
                wait = (
                    ["23 min", "3 min", "1 h 12 min", "42 min", "6 h 42 min"][k]
                    if i == 2
                    else ["23 分", "3 分", "1 小时 12 分", "42 分", "6 小时 42 分"][k].replace(
                        "时", "時" if i else "时"
                    )
                )
                if case == "missing" and k == 1:
                    txt, wait = "", t("暂无数据", "暫無資料", "Unavailable")
                entries.append(dict(section=category, name=v, phase=txt, remaining=wait))
    elif route == "wm":
        name = t("膛线 · 卖单", "膛線 · 賣單", "Serration · sell orders")
        for n, price in enumerate((12, 14, 15, 18, 20), 1):
            online = n <= 3
            entries.append(
                dict(
                    number=str(n),
                    seller=f"Tenno-{n:02}",
                    price=f"{price}p",
                    quantity=f"×{n}",
                    status=t("游戏内", "遊戲中", "In game")
                    if online
                    else t("在线", "在線", "Online"),
                    ingame=online,
                    details="" if n < 4 else "R0",
                    reputation=f"+{n * 21}",
                )
            )
        if case == "missing":
            intro.append(t("部分挂单暂不可用", "部分掛單暫不可用", "Some listings unavailable"))
    elif route == "help":
        for k, (c, d) in enumerate(
            zip(
                t(
                    ["时效", "裂隙", "奸商", "周常", "物品挂单", "遗物查询"],
                    ["週期", "裂縫", "虛空商人", "每週", "物品掛單", "遺物查詢"],
                    ["timers", "fissures", "baro", "weekly", "wm", "relic"],
                ),
                t(
                    [
                        "查看昼夜与轮换",
                        "按任务和派系筛选",
                        "查询到访与货单",
                        "查看本周可领取奖励",
                        "比较当前价格",
                        "查看遗物掉落",
                    ],
                    [
                        "查看晝夜與輪換",
                        "依任務和派系篩選",
                        "查詢到訪與貨單",
                        "查看本週獎勵",
                        "比較目前價格",
                        "查看遺物掉落",
                    ],
                    [
                        "View active cycles",
                        "Filter active missions",
                        "Check the next visit",
                        "Review weekly rewards",
                        "Compare prices",
                        "Find relic drops",
                    ],
                ),
            )
        ):
            entries.append(
                dict(
                    section=t("世界状态", "世界狀態", "World")
                    if k < 4
                    else t("物品与交易", "物品與交易", "Items"),
                    command=c,
                    description=d,
                )
            )
    elif route == "natahgasa":
        if case == "late":
            intro.append(
                t(
                    "上期货单 · 本周尚未更新",
                    "上期貨單 · 本週尚未更新",
                    "Previous rotation · awaiting update",
                )
            )
        else:
            intro.append(t("轮换剩余 2 天 7 小时", "輪換剩餘 2 天 7 小時", "2d 7h remaining"))
        offers = t(
            ["裂罅破解器", "Umbra Forma", "5 × 荧尘储藏箱", "5 × 赤毒 ×20,000"],
            ["裂罅破解器", "Umbra Forma", "5 × 螢塵儲藏箱", "5 × 赤毒 ×20,000"],
            ["Veiled Riven Cipher", "Umbra Forma", "5 × Vosfor Cache", "5 × Kuva ×20,000"],
        )
        for n, offer in enumerate(offers):
            entries.append(
                dict(
                    offer=offer,
                    limit=t("限购 1", "限購 1", "Limit 1") if n == 3 else "",
                    costs=t("代币", "代幣", "Tokens")
                    + f" ×{100 * (n + 1)} + "
                    + t("液压流体", "液壓流體", "Hydraulic Fluid")
                    + f" ×{n * 20 + 40}",
                )
            )
    else:
        intro.extend(
            t(
                [
                    "每日活动",
                    "突击任务 · 3 个阶段",
                    "第 1 阶段　木星 · 防御",
                    "第 2 阶段　金星 · 生存",
                    "第 3 阶段　地球 · 歼灭",
                ],
                [
                    "每日活動",
                    "突擊任務 · 3 個階段",
                    "第 1 階段　木星 · 防禦",
                    "第 2 階段　金星 · 生存",
                    "第 3 階段　地球 · 殲滅",
                ],
                [
                    "Daily activities",
                    "Sortie · 3 stages",
                    "1   Jupiter · Defense",
                    "2   Venus · Survival",
                    "3   Earth · Exterminate",
                ],
            )
        )
    if case == "empty":
        return Sheet("default", lang, name, intro=(label("empty", lang),), sample=True)
    return Sheet(
        route,
        lang,
        name,
        rows_for(route, entries) if entries else (),
        tuple(intro),
        tuple(note),
        "SDJK",
        sample=True,
    )
