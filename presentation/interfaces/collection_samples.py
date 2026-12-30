"""卡片库共用的离线显示样例。只含演示文本，不能用作货单或游戏数据源。"""

from __future__ import annotations

from .catalog import FIELDS, LANGS


def collection_sample(route, lang, case):
    index = LANGS.index(lang)

    def tr(zh, tc, en):
        return (zh, tc, en)[index]

    def record(i):
        pair = i % 2
        item = tr(
            ("裂罅破解器", "遗物组合包"),
            ("裂罅破解器", "遺物組合包"),
            ("Veiled Riven Cipher", "Relic Pack"),
        )[pair]
        place = ("E Prime", "V Prime")[pair]
        mission = tr(("歼灭", "生存"), ("殲滅", "生存"), ("Exterminate", "Survival"))[pair]
        enemy = ("Grineer", "Corpus")[pair]
        relic = tr(("古纪 A1", "前纪 B2"), ("古紀 A1", "前紀 B2"), ("Lith A1", "Meso B2"))[pair]
        section = tr(("每日", "每周"), ("每日", "每週"), ("Daily", "Weekly"))[int(i >= 2)]
        if route in ("voidtrader", "steelpath", "primevault"):
            section = tr(("消耗品", "遗物"), ("消耗品", "遺物"), ("Consumables", "Relics"))[pair]
        elif route == "clanrewards":
            section = tr(("地球", "金星"), ("地球", "金星"), ("Earth", "Venus"))[int(i >= 2)]
        elif route == "drops":
            section = tr(
                ("任务奖励", "遗物奖励"),
                ("任務獎勵", "遺物獎勵"),
                ("Mission rewards", "Relic rewards"),
            )[int(i >= 2)]
        elif route == "conclave":
            section = tr(
                ("每日挑战", "每周挑战"), ("每日挑戰", "每週挑戰"), ("Daily tasks", "Weekly tasks")
            )[int(i >= 2)]
        start = tr("剩余 ", "剩餘 ", "")
        left = start + str((7, 11, 23, 42)[i]) + tr(" 分", " 分", " min")
        amount = (40, 55, 72, 95)[i]
        cost = f"{amount}p"
        p = tr(("地球", "金星"), ("地球", "金星"), ("Earth", "Venus"))[pair]
        goal = tr("完成指定任务", "完成指定任務", "Complete the objective")
        name = tr(
            ("夜灵平野", "奥布山谷"), ("夜靈平野", "奧布山谷"), ("Plains of Eidolon", "Orb Vallis")
        )[pair]
        if route in ("nightwave", "checklist"):
            name = tr(
                ("完成突击", "打开遗物"),
                ("完成突擊", "開啟遺物"),
                ("Complete a Sortie", "Open Relics"),
            )[pair]
        elif route == "mastery":
            name = ("Braton Prime", "Lex Prime")[pair]
            section = tr("主武器", "主武器", "Primary")
        elif route == "openrelic":
            section = (
                tr("虚空裂隙", "虛空裂縫", "Void fissures")
                if i < 2
                else tr("虚空风暴", "虛空風暴", "Void Storms")
            )
        elif route in ("news", "events"):
            name = tr("本周活动消息", "本週活動消息", "Weekly update") + " " + str(i + 1)
        elif route == "bounty":
            name = tr(
                ("搜索并救援", "取回物品"),
                ("搜索並救援", "取回物品"),
                ("Search and Rescue", "Recover the item"),
            )[pair]
        elif route == "rank":
            name = ("Braton Prime", "Lex Prime")[pair]
        elif route == "calendar":
            name = tr(
                ("选择奖励", "待办清单"), ("選擇獎勵", "待辦清單"), ("Pick a reward", "To-do list")
            )[pair]
        elif route == "construction":
            name = ("Balor Fomorian", "Razorback Armada")[pair]
        if route == "tenet":
            weapon = tr(
                ("信条·集议", "信条·枢密", "信条·铁晶磁轨炮", "信条·格里高利"),
                ("教條 堅達", "教條 執刑", "教條 鐵晶磁軌炮", "教條 格里戈利"),
                ("Tenet Agendus", "Tenet Exec", "Tenet Ferrox", "Tenet Grigori"),
            )[i]
        elif route == "coda":
            weapon = tr(
                ("终幕·低音爆囊", "终幕·横痃重炮", "终幕·突触生化枪", "终幕·啐沫者"),
                ("勾瘩 孢索肢囊", "勾瘩 疫囊毒砲", "勾瘩 突觸生化槍", "勾瘩 啐沫者"),
                ("Coda Bassocyst", "Coda Bubonico", "Coda Synapse", "Coda Tysis"),
            )[i]
        else:
            weapon = ("Braton", "Lex", "Paris", "Furis")[i]
        rank = tr("已完成", "已完成", "Completed") if not pair else tr("待办", "待辦", "To do")
        base = (
            tr("机体蓝图", "機體藍圖", "Chassis Blueprint")
            if not pair
            else tr("系统蓝图", "系統藍圖", "Systems Blueprint")
        )
        values = {
            "language": tr("简体中文", "繁體中文", "English"),
            "link": f"example.invalid/news/{i + 1}",
            "deviation": tr("防御强化", "防禦強化", "Extra defenses"),
            "risk": tr("浓雾", "濃霧", "Fog"),
            "additional": tr("弹药不足", "彈藥不足", "Low ammunition"),
            "materials": tr("日光", "日光", "Sunlight") if i == 0 else "",
            "section": section,
            "number": str(i + 1),
            "name": name,
            "weapon": weapon,
            "element": tr(("冰冻", "火焰"), ("冰凍", "火焰"), ("Cold", "Heat"))[pair],
            "bonus": ("37.2%", "56.8%", "42.3%", "29.1%")[i],
            "variants": ("Prime", "Prime · MK1")[pair],
            "offer": item,
            "price": str(10 + i * 5) + tr(" 苦栓", " 苦栓", " Pathos Clamps")
            if route == "acrichis"
            else cost,
            "ducats": str((15, 100, 25, 65)[i]),
            "credits": f"{amount * 1000:,}",
            "costs": str(10 + i * 5)
            + " "
            + (
                tr("碎块", "碎塊", "Slivers")
                if route == "slivershop"
                else tr("阿耶", "阿耶", "Aya")
                if route == "primevault"
                else tr("精华", "精華", "Essence")
            ),
            "limit": str(pair + 1),
            "points": str(500 * (i % 2 + 1)),
            "reward": tr("协助 ", "協助 ", "Support ") + enemy + " · " + item
            if route == "invasions"
            else item + " ×" + str(i + 1),
            "sale": cost,
            "original": str(amount + 30) + "p",
            "stock": f"{20 + i} / 80",
            "remaining": left,
            "duration": left if pair else tr("长期在售", "長期在售", "Ongoing"),
            "phase": tr(("白天", "温暖"), ("白天", "溫暖"), ("Day", "Warm"))[pair],
            "era": relic.split()[0],
            "node": place if route == "arbtable" else f"{place} ({p})",
            "planet": p,
            "target": tr(
                ("远古治愈者", "远古干扰者"),
                ("遠古治癒者", "遠古干擾者"),
                ("Ancient Healer", "Ancient Disruptor"),
            )[pair],
            "mission": mission,
            "stage": str(i + 1),
            "faction": enemy,
            "activity": mission + " · " + enemy,
            "modifier": tr("仅限步枪", "僅限步槍", "Rifle only") if i == 0 else "",
            "level": ("130–135", "135–140", "145–150", "150–155")[i],
            "description": tr("完成 3 次任务", "完成 3 次任務", "Complete 3 missions"),
            "matchup": place + " · Grineer / Corpus",
            "progress": rank
            if route == "checklist"
            else ("51% / 49%" if route == "invasions" else f"{amount}%"),
            "floor": f"{i + 1:02}",
            "objective": goal,
            "time": f"{8 + i:02}:00",
            "rating": ("A", "B", "S", "A+")[i],
            "standing": "4,500",
            "tags": tr("精英", "菁英", "Elite") if pair else "",
            "mode": tr("团队", "團隊", "Team"),
            "date": f"07 / {i + 1:02}",
            "event": tr("战术警报", "戰術警報", "Tactical Alert"),
            "rarity": tr(("常见", "稀有"), ("常見", "稀有"), ("Common", "Rare"))[pair],
            "platinum": cost,
            "ratio": ("1.7", "2.4")[pair],
            "chance": f"{25 + i * 5}%",
            "relic_name": relic,
            "slot": tr(("常见槽", "稀有槽"), ("常見槽", "稀有槽"), ("Common slot", "Rare slot"))[
                pair
            ],
            "part": "Volt Prime " + base,
            "round": f"#{i + 1}",
            "grade": tr(("完整", "光辉"), ("完整", "光輝"), ("Intact", "Radiant"))[pair],
            "traces": str(100 * pair),
            "source": f"{place} · {mission}",
            "acquisition": f"{12 + i}.5%",
            "owned": f"{pair} / 1",
            "low": f"{amount - 8}p",
            "high": f"{amount + 8}p",
            "previous": f"{amount - 3}p",
            "seller": f"Tenno-{i + 1:02}",
            "reputation": f"+{i + 12}",
            "status": tr("可掉落", "可掉落", "Available")
            if route in ("parts", "farm")
            else tr("游戏内", "遊戲中", "In game"),
            "attributes": tr(
                "暴击 +102%  暴伤 +80%",
                "暴擊 +102%  暴傷 +80%",
                "Critical chance +102%  Critical damage +80%",
            ),
            "age": tr("3 小时", "3 小時", "3 h"),
            "details": goal if route == "calendar" else "R8",
            "ephemera": tr("有", "有", "Yes") if pair else "",
        }
        if route == "mastery":
            values["progress"] = rank
        fields = FIELDS[route]
        if case == "long" and i == 0:
            key = next(
                k
                for k in (
                    "weapon",
                    "offer",
                    "name",
                    "reward",
                    "part",
                    "source",
                    "node",
                    "matchup",
                    "objective",
                    "seller",
                    "mission",
                    "relic_name",
                )
                if k in fields
            )
            values[key] += (
                " · " + tr("超长名称换行测试", "超長名稱換行測試", "Long text wrapping test") * 4
            )
        if case == "missing" and i == 1:
            key = next(
                (
                    k
                    for k in (
                        "bonus",
                        "costs",
                        "price",
                        "remaining",
                        "status",
                        "chance",
                        "reputation",
                        "reward",
                        "details",
                        "progress",
                    )
                    if k in fields
                ),
                fields[-1],
            )
            values[key] = tr("待更新", "待更新", "Pending")
        return {key: values[key] for key in fields}

    count = 3 if route in ("sortie", "archon") else 4
    return [record(i) for i in range(count)]
