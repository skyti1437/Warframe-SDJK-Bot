# -*- coding: utf-8 -*-
"""渲染层「语义配色」回归测试（python3 tests/test_render_semantic_colors.py）

2026-09-12 玩家反馈：
  · 「任务类型单独标记加个颜色吧，现在像和后面文字是一块的」
  · 「信条/终幕这个元素和元素加成分别来个其他颜色吧，然后没对齐真的好丑」
  · 「这个等级做的有些不美观」

对应实现全在 `core/render.py`：把任务类型 / 挑战名 / 派系 / 元素 / 加成百分比
切成 token 再上色，等级徽章全卡统一宽度。这里守住最容易被后续改动破坏的三点：

1. **词的左右边界**：中文没有词边界，若不加 `(?:^|(?<=[\\s　｜（]))…(?=[\\s　｜）]|$)`
   这类守卫，「电磁力场装置」里的「磁力」、「致命冲击」里的「冲击」都会被染色，
   看起来像卡出错了。
2. **行首任务类型切分**：官方赏金名自带类型词的档位（刺杀指挥官 / 物资回收）
   不加前缀，靠 `_split_leading_type` 把开头的类型词染色。
3. **元素/加成两列对齐的识别式**（`_PAIR_RE`）：只有它能匹配的行才进列对齐。
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import formatters as fmt  # noqa: E402
from core import asset_packs, i18n  # noqa: E402
import edition  # noqa: E402
from core import render as R  # noqa: E402
from core.webpanel import _panel_sample  # noqa: E402
from asset_pack_cases import import_pack, offline  # noqa: E402

DetailedRenderer = edition.detailed_renderer(R.ImageRenderer)

FAILED: list[str] = []


def check(name: str, cond: bool, detail: str = ""):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  -> {detail}" if detail and not cond else ""))
    if not cond:
        FAILED.append(name)


def toks(text: str) -> list[str]:
    return [m.group(0) for m in R._TOKEN_RE.finditer(text)]


# --------------------------------------------------------------- 词表
_NODES = json.loads((ROOT / "core" / "data" / "de" / "nodes_zh.json").read_text(encoding="utf-8"))

check("任务类型词表非空", len(R.MISSION_TYPE_WORDS) >= 30, str(len(R.MISSION_TYPE_WORDS)))
# 官方 missionName 的全部中文类型都必须在词表里（否则那些档位不会上色）
_official = {v["type"] for v in _NODES.values() if v.get("type")}
_missing = sorted(_official - set(R.MISSION_TYPE_WORDS))
check("节点官方任务类型全部覆盖", not _missing, str(_missing))
# ExportBounties 末阶段映射出来的类型（含官方 MT 里没有的「伏击/资源回收」）也都在
_enc = set(fmt._BOUNTY_ENC_ZH.values())
check(
    "末阶段映射的类型全部覆盖",
    not (_enc - set(R.MISSION_TYPE_WORDS)),
    str(sorted(_enc - set(R.MISSION_TYPE_WORDS))),
)
# 长的必须排在前面，否则「资源回收」会被「回收」抢先匹配
check(
    "长词优先（资源回收 在 回收 之前）",
    R.MISSION_TYPE_WORDS.index("资源回收") < R.MISSION_TYPE_WORDS.index("回收"),
)
check(
    "长词优先（移动防御 在 防御 之前）",
    R.MISSION_TYPE_WORDS.index("移动防御") < R.MISSION_TYPE_WORDS.index("防御"),
)
check(
    "元素词表含 7 种 Progenitor 元素",
    {"冲击", "火焰", "冰冻", "电击", "毒素", "磁力", "辐射"} <= set(R.ELEMENT_WORDS),
    str(R.ELEMENT_WORDS),
)
check(
    "每种语义色互不相同",
    len({R.MISSION_TYPE_COLOR, R.CHALLENGE_COLOR, R.FACTION_COLOR, R.ELEMENT_COLOR, R.BONUS_COLOR})
    == 5,
)

# ------------------------------------------------- 词边界（防误染）
check(
    "整行任务类型被切成 token",
    "歼灭" in toks("　▸ 歼灭 核心样本｜40-60级"),
    str(toks("　▸ 歼灭 核心样本｜40-60级")),
)
check(
    "行首任务类型被切成 token（无左边界也算）",
    toks("歼灭 核心样本")[0] == "歼灭",
    str(toks("歼灭 核心样本")),
)
# ⚠️ 负例：这些词出现在**别的词中间**，绝不能被单独染色
check(
    "「电磁力场装置」里的「磁力」不误染",
    "磁力" not in toks("2 × 电磁力场装置"),
    str(toks("2 × 电磁力场装置")),
)
check("「致命冲击」里的「冲击」不误染", "冲击" not in toks("致命冲击"), str(toks("致命冲击")))
check(
    "「磁力王」里的「磁力」不误染（后面没有边界）",
    "磁力" not in toks("磁力王"),
    str(toks("磁力王")),
)
check("「生存物资」里的「生存」不误染", "生存" not in toks("生存物资"), str(toks("生存物资")))

# ------------------------------------------------- 元素 / 加成百分比
_elem_toks = toks("· 信条·集议（Tenet Agendus）　毒素 35.3%")
check("元素被切成 token", "毒素" in _elem_toks, str(_elem_toks))
check("加成百分比被切成 token", "35.3%" in _elem_toks, str(_elem_toks))
check("整数百分比也认", "25%" in toks("冲击 25%"), str(toks("冲击 25%")))
check(
    "百分比 token 不吞普通数字",
    not any("%" in t for t in toks("1,500 现金匣、50 内融核心")),
    str(toks("1,500 现金匣、50 内融核心")),
)

# ------------------------------------------------- 派系
for _f in ("Grineer", "Corpus", "科腐者", "炽蛇军", "合一众", "奥罗金", "低语者"):
    check(
        f"派系 token：{_f}",
        _f in toks(f"· 歼灭 粉碎邪教｜50-70级｜{_f}") or _f in toks(f"· {_f} 的据点"),
        str(toks(f"· 歼灭 粉碎邪教｜50-70级｜{_f}")),
    )
check(
    "「合一众」在 ｜ 后仍被切成 token",
    "合一众" in toks("防御 带他们回家｜50-70级｜合一众"),
    str(toks("防御 带他们回家｜50-70级｜合一众")),
)

# ------------------------------------------------- 行首任务类型切分
check(
    "_split_leading_type：类型 + 名称",
    R._split_leading_type("刺杀 指挥官") == ("刺杀", "指挥官"),
    str(R._split_leading_type("刺杀 指挥官")),
)
check(
    "_split_leading_type：类型自带冒号时一起吃掉",
    R._split_leading_type("刺杀：H-09 坦克") == ("刺杀：", "H-09 坦克"),
    str(R._split_leading_type("刺杀：H-09 坦克")),
)
check(
    "_split_leading_type：长词优先（资源回收）",
    R._split_leading_type("资源回收 取回被偷的器物")[0] == "资源回收",
    str(R._split_leading_type("资源回收 取回被偷的器物")),
)
check(
    "_split_leading_type：无类型时原样返回",
    R._split_leading_type("核心样本｜40-60级") == ("", "核心样本｜40-60级"),
    str(R._split_leading_type("核心样本｜40-60级")),
)
check(
    "_split_leading_type：节点名不带类型时不误切",
    R._split_leading_type("地狱净化：科腐者｜115-120级")[0] == "",
    str(R._split_leading_type("地狱净化：科腐者｜115-120级")),
)
check(
    "_split_leading_type：3 级隔离库赏金 不误切",
    R._split_leading_type("3 级隔离库赏金｜50-60级")[0] == "",
    str(R._split_leading_type("3 级隔离库赏金｜50-60级")),
)

# ------------------------------------------------- 元素/加成两列对齐识别
for _row in (
    "· 信条·集议（Tenet Agendus）　毒素 35.3%",
    "· 终幕·低音爆囊（Coda Bassocyst）　磁力 42.9%",
    "· 终幕·啐沫者（Coda Tysis）　火焰 53.4%",
):
    _cells = R._split_cells(R._strip_emoji(_row)[0])
    check(
        f"两格且第二格是「元素 百分比」：{_row[:12]}…",
        bool(_cells) and len(_cells) == 2 and bool(R._PAIR_RE.match(_cells[1])),
        str(_cells),
    )
# 负例：注释行第二格不是「元素 百分比」，不该进列对齐
for _row in (
    "※ 元素加成每 4 天重生成　距下次 3天13小时（09-16 00:00 UTC）",
    "※ 快照 09-12 09:51（本轮快照）　以游戏内商店为准",
    "　▸ 歼灭 核心样本｜40-60级",
):
    _cells = R._split_cells(R._strip_emoji(_row)[0]) or []
    check(
        f"非加成行不进列对齐：{_row[:14]}…",
        not (len(_cells) == 2 and R._PAIR_RE.match(_cells[1])),
        str(_cells),
    )


def check_preview_chips(renderer, locale, eras, *, fonts=None):
    framed = {}
    draw_tokens = renderer._draw_tokens_text

    def trace(draw, text, *args, **kwargs):
        start = chamfer.call_count
        end = draw_tokens(draw, text, *args, **kwargs)
        for token in re.findall(r"\[[^\]]+\]", text):
            color = R._token_style(token)[2]
            framed[token] = any(
                call.kwargs.get("outline") == color for call in chamfer.call_args_list[start:]
            )
        return end

    with (
        i18n.use_lang(locale),
        patch.object(R, "_chamfer", wraps=R._chamfer) as chamfer,
        patch.object(renderer, "_draw_tokens_text", side_effect=trace),
    ):
        path = renderer.render(*_panel_sample(), fonts=fonts)
    check(
        f"{locale} 外观预览四个遗物纪元均实绘胶囊边框",
        bool(path) and framed == {f"[{era}]": True for era in eras},
        str(framed),
    )


async def check_tc_semantics(pack_dir):
    with tempfile.TemporaryDirectory(prefix="sdjk-tc-render-") as temporary, offline():
        manager = asset_packs.AssetPackManager(Path(temporary))
        try:
            await import_pack(manager, Path(pack_dir), "locale-tc")
            await import_pack(manager, Path(pack_dir), "fonts-tc")
            registry = await i18n.LocaleProvider(manager).request()
            await check_help_colors(manager, registry, Path(temporary))
            renderer = DetailedRenderer(Path(temporary) / "preview")
            renderer.asset_packs = manager
            with i18n.use_registry(registry), i18n.use_lang("tc"):
                check_preview_chips(
                    renderer, "tc", ("古紀", "前紀", "中紀", "後紀"), fonts=renderer.locale_fonts()
                )
        finally:
            await manager.close()
        with i18n.use_registry(registry), i18n.use_lang("tc"):
            tint = {
                R.GREEN: ("遊戲內上線", "上線", "已抵達"),
                R.BLUE: ("網頁上線",),
                R.INK_FAINT: ("離線", "未評級"),
                (168, 148, 112): ("信譽 42",),
                R.GOLD_BRIGHT: ("滿級", "零級", "300 杜卡德", "★鋼鐵纖維"),
                R.AMBER: ("剩餘 不到 1 分鐘", "剩餘 1 天 2 小時 3 分鐘", "已結束", "3 小時 後抵達"),
                R.VIOLET: ("夜晚", "夜間", "沃姆", "Vome"),
                (232, 150, 96): ("白天", "白晝", "溫暖", "法斯", "Fass"),
                R.CYAN: (
                    "寒冷",
                    "虛空風暴",
                    "10.5萬現金",
                    "120000 現金",
                    "12 萬現金",
                    *R._MISSION_TYPE_WORDS_TC,
                ),
                (140, 190, 240): ("3日4時",),
                R.RED: ("鋼韌之道", "鋼韌", "執政官"),
                R.RARITY_GOLD: ("100 杜卡德", "100 Orokin 杜卡德金幣"),
                R.RARITY_SILVER: ("45 杜卡德", "65 杜卡德"),
                R.RARITY_BRONZE: ("15 杜卡德", "25 杜卡德"),
                R.ELEMENT_COLOR: tuple(word for word in R._ELEMENT_WORDS_TC if word != "虛空"),
                R.FACTION_COLOR: R._FACTION_WORDS_TC,
                R.BLUEPRINT: ("▣Gara 機體 藍圖",),
            }
            for color, words in tint.items():
                for word in words:
                    check(
                        f"繁中語義標記 {word}",
                        toks(word) == [word] and R._token_style(word)[3] == color,
                    )
            check("繁中文字邊界", not toks("致命衝擊｜電磁力場裝置｜無盡巡迴裝置"))
            check(
                "繁中虛空僅在面板元素高亮，星圖小節頭不誤染",
                not toks("◆ 虛空（第 657 週）")
                and [m.group(0) for m in R._find_card_tokens("虛空 ×1.5", panel_elements=True)]
                == ["虛空"]
                and R._token_style("虛空")[3] == R.VIOLET,
            )
            check(
                "繁中賞金拆類型", R._split_leading_type("移動防禦：挑戰") == ("移動防禦：", "挑戰")
            )
            for zh, tc in (
                ("古纪", "古紀"),
                ("前纪", "前紀"),
                ("中纪", "中紀"),
                ("后纪", "後紀"),
                ("安魂", "鎮魂"),
                ("全能", "全紀"),
                ("先锋", "先鋒"),
                ("常见", "常見"),
                ("罕见", "罕見"),
                ("稀有", "稀有"),
            ):
                with i18n.use_lang("zh"):
                    expected = R._token_style(f"[{zh}]")
                check(f"繁中括號芯片 [{tc}]", expected[1] and R._token_style(f"[{tc}]") == expected)
            check(
                "繁中裂縫標記芯片",
                R._mark_chip_colors()["鋼韌之道"] == R.RED
                and R._mark_chip_colors()["虛空風暴"] == R.CYAN,
            )
            check(
                "繁中計時欄",
                R._TIMER_RE.fullmatch("剩餘 2 小時 5 分鐘") is not None
                and R._TIMER_ALT_RE.fullmatch("1 分鐘 後開始") is not None,
            )
            check(
                "繁中平台徽章",
                R.ImageRenderer._parse_footer("平台：國際服 · warframe.market")
                == ("國際服", ["warframe.market"]),
            )
            check(
                "繁中遺物機率表頭",
                bool(
                    R._card_table_blocks(
                        ["　稀有度　獎勵　杜卡德　白金　杜／白金　機率"], limited=False
                    )[1]
                ),
            )
            for title in (
                "仲裁時間表",
                "仲裁排程",
                "指令一覽",
                "可訂閱類型",
                "鋼韌之道侵襲",
                "價格排行",
                "裂罅熱度",
                "遺物入庫",
                "遺物出庫",
                "遺物列表",
                "部件出處",
                "虛空商人",
                "風暴任務",
                "掃描目標",
                "詞條範圍",
                "裂罅融合",
                "配卡推薦 · 梵魔",
            ):
                check(f"繁中表格標題 {title}", R.is_table_title(title))
            for title in ("指令一覽", "可訂閱類型", "訂閱", "訂閱幫助", "幫助"):
                check(f"繁中雙欄說明 {title}", R._is_plain_body_title(title))
        with i18n.use_lang("zh"):
            check("簡中杜卡德原配色", R._token_style("100 杜卡德")[3] == R.GOLD_BRIGHT)


async def check_help_colors(manager, registry, root):
    from types import SimpleNamespace

    from test_card_locale_audit import AuditRenderer, validate_page, verify_help_columns
    from test_message_output import plugin

    host = SimpleNamespace(cfg={"disabled_commands": []})
    with i18n.use_registry(registry):
        for locale in ("zh", "en", "tc"):
            with i18n.use_lang(locale):
                renderer = AuditRenderer(root / locale, required=False)
                renderer.asset_packs = manager
                fonts = renderer.tc_fonts() if locale == "tc" else None
                assert locale != "tc" or fonts is not None
                reply = await plugin.WarframeSDJK._h_help(host, None, None, "pc")
                path = renderer.render(
                    "Guide",
                    reply.lines,
                    reply.footer,
                    semantic=reply.card_page(),
                    fonts=fonts,
                )
                assert path and renderer._table_mode is True, locale
                (trace,) = renderer.pages
                assert trace["kicker"] == "COMMAND CODEX", locale
                validate_page(trace, locale, "help")
                with R.Image.open(path) as image:
                    verify_help_columns(image, trace)
                print(f"[PASS] {locale} 全量帮助双列与指令区四色像素")


with tempfile.TemporaryDirectory(prefix="sdjk-preview-chips-") as temporary:
    renderer = DetailedRenderer(Path(temporary))
    check_preview_chips(renderer, "zh", ("古纪", "前纪", "中纪", "后纪"))
    check_preview_chips(renderer, "en", ("Lith", "Meso", "Neo", "Axi"))
    # 低样本仲裁评级带全角「＊」时表格单元格仍应保留对应档位着色而非退回纯白 INK。
    from core import arbi as _arbi

    for _grade, _expected_color in (
        (f"S{_arbi.LOW_MARK}", R._token_style("S")[3]),
        (f"A+{_arbi.LOW_MARK}", R._token_style("A+")[3]),
        (f"A{_arbi.LOW_MARK}", R._token_style("A")[3]),
    ):
        _label = _grade.strip("[]").rstrip("*＊")
        assert R._token_style(_label)[3] == _expected_color and _expected_color is not None, _grade
    _arbi_img = R.Image.new("RGBA", (600, 120), R.BG_TOP + (255,))
    _arbi_draw = R.ImageDraw.Draw(_arbi_img)
    _arbi_font = renderer.fonts.get("bold", R.FS_BODY)
    _arbi_row = {
        "thead": False,
        "table_columns": [(0, 180, "rating"), (190, 120, "mission")],
        "table_lines": [[f"S{_arbi.LOW_MARK} 100"], ["防御"]],
    }
    renderer._draw_card_table_row(_arbi_draw, _arbi_row, 20, 20, _arbi_font)
    _s_col = R._token_style("S")[3]
    _has_s_pixel = any(
        abs(px[0] - _s_col[0]) + abs(px[1] - _s_col[1]) + abs(px[2] - _s_col[2]) <= 12
        for px in _arbi_img.crop((16, 16, 120, 80)).getdata()
    )
    if not _has_s_pixel:
        FAILED.append("低样本仲裁评级全角＊表格着色")
    else:
        print("[PASS] 低样本仲裁评级全角＊表格保留对应档位着色")

if pack_dir := os.environ.get("SDJK_AUDIT_PACKS"):
    asyncio.run(check_tc_semantics(pack_dir))
else:
    print("[SKIP] 繁中語義配色需要 SDJK_AUDIT_PACKS 指向離線真包")

print()
if FAILED:
    print(f"✗ {len(FAILED)} 项失败：" + "、".join(FAILED))
    sys.exit(1)
print("✓ 全部通过")
