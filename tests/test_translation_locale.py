# -*- coding: utf-8 -*-
"""译名体系守卫：防止**国服**叫法混进国际服卡片。

背景（2026-09-11 实测 DE 官方导出，共 15.5 万条简中字符串）：

    Grineer  英文出现 558 次 ｜「克隆尼」0 次
    Corpus   英文出现 507 次 ｜「科普斯」0 次
    Infested 英文出现 515 次 ｜「感染体」1 次
    Sentient 英文出现 252 次 ｜「心智者」0 次
    Corrupted 英文出现 38 次 ｜「堕落者」0 次
    Narmer   英文出现 39 次 ｜「纳玛」0 次
    Orokin   英文出现 115 次 ｜「奥罗金」3436 次   ← 官方确实译了这个

即：**DE 官方简中不翻译派系名，保留英文**（如「借 Grineer 自己的旗帜来嘲弄、羞辱他们。」），
而「克隆尼 / 科普斯 / 心智者 / 堕落者 / 纳玛」是**国服**叫法。两者混用会让译名体系不一致。

本测试扫描所有**面向输出**的代码与数据文件，一旦出现国服叫法即失败。
`core/data/aliases.json` 与 `translate.json` 是**输入别名/词典表**，保留国服同义词是
有意为之（用户按国服习惯输入也要能匹配上），故显式放行。

另外**国服平台自身需要一套译名表**（-cn 时用 克隆尼/科普斯 …），这类表用行标记
``# >>> CN-LOCALE-TABLE`` … ``# <<< CN-LOCALE-TABLE`` 圈起来即可豁免。
刻意做「区域豁免」而不是「整文件豁免」：国服词只允许出现在那张表里，
散落到任何别处（日志、兜底文案、拼接的 f-string）依然会被拦下。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FAILED: list[str] = []


def check(name: str, cond: bool, detail: str = ""):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  -> {detail}" if detail and not cond else ""))
    if not cond:
        FAILED.append(name)


# 国服叫法（不得出现在面向输出的文案里）
BANNED = [
    "克隆尼",
    "科普斯",
    "感染体",
    "堕落者",
    "心智者",
    "纳玛",
    "斯卡德拉",
    "技术腐化",
    "塑形块",
    "执刑官碎片",
    "赋能解锁器",
    "延伸适配器",
    "传说级核心",
    "Orokin 催化剂",
    "Orokin 反应堆",
    # 自造译名，官方分别是「巴罗尔巨人战舰」「利刃豺狼舰队」
    "巴洛巨舰",
    "剃刀舰队",
    "剃刀背",
]

# 输入别名 / 词典表：允许含国服同义词
ALLOWLIST = {
    "core/data/aliases.json",
    "core/data/translate.json",
    # 以下为 DE 官方导出（由 build_de_data.py 生成），是**数据**不是面向输出的文案：
    # 官方简中里本身就会出现「堕落者」等词（如某些 Mod 名），不能当自造译名拦下。
    "core/data/de/languages_zh.json",
    "core/data/de/challenges_zh.json",
    "core/data/de/mod_names_zh.json",
    "core/data/de/recipe_names_zh.json",
    "core/data/de/nodes_zh.json",
    "core/data/de/mission_types_zh.json",
    # 敌人基准数值表（由 build_damage_data.py 从极镜数据生成）：
    # 里面的 zh 是**匹配用**的社区译名，且与 DE 官方单位名同构 ——
    # 例如 Corrupted Ancient 作「远古堕落者」，官方 Corrupted 系单位
    # 本身就带「堕落」前缀（堕落枪兵 / 堕落轰击者）。JSON 没法用行尾
    # `# INTL` 豁免，故整表放行。
    "core/data/enemies.json",
    # wiki 简介卡片数据（2026-09-24；2026-09-25 起随包分发）：构建期从知识库抽取。
    # 放行原因同 de/*_zh.json ——
    # 正文是 DE 官方简中原文，会出现「异变感染体」这类**官方复合词**
    # （导出实测：异变感染体立柱爆裂包囊），BANNED 里的裸词「感染体」
    # 会在这类复合词上误报。
    "core/data/wiki_intro.json",
}

targets: list[Path] = [ROOT / "main.py"]
targets += sorted((ROOT / "core").glob("*.py"))
# ★ 排除 core/data/_cache/：那是构建脚本的**原始下载缓存**（DE 的 dict.zh.json
#   同时含国际服/国服全部中文变体，逐词检查必然误报），不会随插件分发
#   （.gitignore 与打包脚本都排除了它）。
targets += sorted(p for p in (ROOT / "core" / "data").rglob("*.json") if "_cache" not in p.parts)

BEG, END = "# >>> CN-LOCALE-TABLE", "# <<< CN-LOCALE-TABLE"


def strip_cn_tables(text: str) -> str:
    """删掉被 ``CN-LOCALE-TABLE`` 标记圈起来的国服译名表区域。

    Args:
        text: 源文件全文。

    Returns:
        去掉国服译名专区后的文本。

    Raises:
        ValueError: 标记不成对（只有开始没有结束）。
    """
    out: list[str] = []
    inside = False
    for line in text.splitlines(True):
        if line.strip() == BEG:
            if inside:
                raise ValueError(f"{BEG} 嵌套")
            inside = True
            continue
        if line.strip() == END:
            if not inside:
                raise ValueError(f"{END} 缺少配对的 {BEG}")
            inside = False
            continue
        if not inside:
            out.append(line)
    if inside:
        raise ValueError(f"{BEG} 未闭合")
    return "".join(out)


def strip_official_unit_names(rel: str, text: str) -> str:
    """只豁免对应字段里的官方完整单位名。"""
    if rel == "core/data/portable_display_names.json":
        data = json.loads(text)
        enemies = data.get("enemies", {})
        # DE 同键 /Lotus/Language/Game/CorruptedAncient，只准这一条敌人身份。
        path = "/Lotus/Types/Enemies/Orokin/OrokinHealingAncientAvatar"
        if enemies.get(path) == "远古堕落者":
            del enemies[path]
        return json.dumps(data, ensure_ascii=False)
    if rel != "core/data/drops.json":
        return text
    # DE 同键：/Lotus/Language/Game/CorruptedAncient。
    # 英文 Corrupted Ancient，简中“远古堕落者”；不是裸派系 Corrupted 的译法。
    official_units = {"远古堕落者"}
    data = json.loads(text)
    data["places"] = {
        pid: "" if label in official_units else label
        for pid, label in data.get("places", {}).items()
    }
    return json.dumps(data, ensure_ascii=False)


def english_intro_output(text: str) -> str:
    """英文简介只输出映射值。中文查找键与来源元数据不进入卡面。"""
    data = json.loads(text)
    return "\n".join(
        [
            *data["lines"].values(),
            *data["titles"].values(),
            *(value for card in data["cards"].values() for value in card.values()),
        ]
    )


_intro_fixture = {
    "lines": {"· 远古堕落者": "· Corrupted Ancient"},
    "titles": {},
    "cards": {"测试卡": {"原文": "英文字段误混堕落者"}},
}
check(
    "英文简介扫描实际输出值，不扫描原中文匹配键",
    english_intro_output(json.dumps(_intro_fixture)) == "· Corrupted Ancient\n英文字段误混堕落者",
)


_drop_fixture = json.dumps({"places": {"0": "远古堕落者"}}, ensure_ascii=False)
check(
    "官方完整掉落单位名可展示",
    "堕落者" not in strip_official_unit_names("core/data/drops.json", _drop_fixture),
)
for _label in ("堕落者", "伪远古堕落者", "远古堕落者 Extra"):
    _raw = json.dumps({"places": {"0": _label}}, ensure_ascii=False)
    check(
        "掉落裸派系与未知扩展不豁免：" + _label,
        "堕落者" in strip_official_unit_names("core/data/drops.json", _raw),
    )
check(
    "官方单位豁免不扩到其它数据字段",
    "堕落者"
    in strip_official_unit_names(
        "core/data/drops.json",
        json.dumps({"places": {"0": "远古堕落者"}, "note": "堕落者"}, ensure_ascii=False),
    ),
)
check(
    "官方掉落单位豁免不扩到其它文件",
    strip_official_unit_names("core/data/other.json", _drop_fixture) == _drop_fixture,
)


_enemy_path = "/Lotus/Types/Enemies/Orokin/OrokinHealingAncientAvatar"
_enemy_names_file = "core/data/portable_display_names.json"
check(
    "完整模拟只豁免同路径的官方单位全名",
    "堕落者"
    not in strip_official_unit_names(
        _enemy_names_file, json.dumps({"enemies": {_enemy_path: "远古堕落者"}}, ensure_ascii=False)
    ),
)
for _enemy_fixture in (
    {"enemies": {"/unverified": "远古堕落者"}},
    {"enemies": {_enemy_path: "堕落者"}},
    {"enemies": {_enemy_path: "远古堕落者"}, "note": "堕落者"},
):
    check(
        "完整模拟其它路径、裸派系与其它字段仍执行术语检查",
        "堕落者"
        in strip_official_unit_names(
            _enemy_names_file, json.dumps(_enemy_fixture, ensure_ascii=False)
        ),
    )


import os  # noqa: E402

if os.environ.get("SDJK_AUDIT_PACKS"):
    from asset_pack_cases import fixture_payloads

    _zh, english = fixture_payloads()
    output = english_intro_output(english.decode("utf-8"))
    check("真包英文输出不含国服叫法", not any(term in output for term in BANNED))

scanned = 0
for p in targets:
    rel = p.relative_to(ROOT).as_posix()
    if rel in ALLOWLIST:
        continue
    try:
        text = p.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        continue
    scanned += 1
    try:
        if rel == "core/data/wiki_intro_en.json":
            text = english_intro_output(text)
        body = strip_official_unit_names(rel, strip_cn_tables(text))
    except ValueError as e:
        check(f"国服译名表标记完整：{rel}", False, str(e))
        continue
    # 行级豁免：行尾带 `# INTL` 的行是**官方国际服译名**（例如 DE 词表里
    # Corrupted 系就叫「堕落枪兵 / 远古堕落者」，含「堕落者」子串），
    # 不是自造国服叫法 —— 逐行跳过，别一刀切。
    body = "\n".join(ln for ln in body.splitlines() if not ln.rstrip().endswith("# INTL"))
    hits = [t for t in BANNED if t in body]
    if hits:
        check(f"输出文案不含国服叫法：{rel}", False, f"命中 {hits}")

check(f"扫描了 {scanned} 个输出相关文件", scanned > 20, f"仅 {scanned} 个")

# ---------------------------------------------------------------- 正确定义
from core import de_worldstate as W  # noqa: E402
from core import formatters as F  # noqa: E402

# 派系：直接对齐 DE 官方简中导出（ExportFactions + dict.zh）
#   Grineer / Corpus / Infestation / SENTIENT 官方保留英文；
#   奥罗金 / 合一众 / 低语者 / 炽蛇军 / 科腐者 / 血色面纱 官方有中文译名。
# 数据由 build_de_data.py 重建 factionsData.json，此处是哨兵断言。
check(
    "FC_GRINEER 保持英文", W.faction_name("FC_GRINEER") == "Grineer", W.faction_name("FC_GRINEER")
)
check("FC_CORPUS 保持英文", W.faction_name("FC_CORPUS") == "Corpus", W.faction_name("FC_CORPUS"))
check(
    "FC_INFESTATION 官方作 Infestation（非 Infested）",
    W.faction_name("FC_INFESTATION") == "Infestation",
    W.faction_name("FC_INFESTATION"),
)
check(
    "FC_SENTIENT 官方作 SENTIENT（全大写）",
    W.faction_name("FC_SENTIENT") == "SENTIENT",
    W.faction_name("FC_SENTIENT"),
)
check("FC_OROKIN 译作奥罗金", W.faction_name("FC_OROKIN") == "奥罗金", W.faction_name("FC_OROKIN"))
check("FC_NARMER 译作合一众", W.faction_name("FC_NARMER") == "合一众", W.faction_name("FC_NARMER"))
check("FC_MITW 译作低语者", W.faction_name("FC_MITW") == "低语者", W.faction_name("FC_MITW"))
check(
    "FC_SCALDRA 译作炽蛇军", W.faction_name("FC_SCALDRA") == "炽蛇军", W.faction_name("FC_SCALDRA")
)
check(
    "FC_TECHROT 译作科腐者", W.faction_name("FC_TECHROT") == "科腐者", W.faction_name("FC_TECHROT")
)
check("未知代码原样返回", W.faction_name("FC_UNKNOWN_XX") == "FC_UNKNOWN_XX")

# 执刑官碎片 -> 官方是「源力石」
check(
    "Amar 碎片官方名", F._ARCHON_SHARD["Amar"][1] == "深红执刑官源力石", F._ARCHON_SHARD["Amar"][1]
)
check(
    "Nira 碎片官方名", F._ARCHON_SHARD["Nira"][1] == "琥珀执刑官源力石", F._ARCHON_SHARD["Nira"][1]
)
check(
    "Boreal 碎片官方名",
    F._ARCHON_SHARD["Boreal"][1] == "蔚蓝执刑官源力石",
    F._ARCHON_SHARD["Boreal"][1],
)

# 官方术语表
for en, cn in [
    ("Exilus Weapon Adapter", "武器特殊功能槽连接器"),
    ("Weapon Primary Arcane Unlocker", "主要武器赋能槽连接器"),
    ("Weapon Secondary Arcane Unlocker", "次要武器赋能槽连接器"),
    ("Orokin Catalyst Blueprint", "奥罗金催化剂蓝图"),
    ("Orokin Reactor Blueprint", "奥罗金反应堆蓝图"),
    ("Crimson Archon Shard", "深红执刑官源力石"),
    ("Legendary Core", "传说核心"),
    # 官方写法是「Mod」而不是「MOD」（name_zh.json: 近战裂罅 Mod / Zaw 裂罅 Mod）
    ("Riven Mod", "裂罅 Mod"),
]:
    check(f"官方术语 {en}", F._CAL_REWARD_CN.get(en) == cn, str(F._CAL_REWARD_CN.get(en)))

check(
    "突击 3 天加成用官方语序",
    F._REWARD_NAME_CN["Affinity Booster Store Item"] == "3 天经验值加成",
    F._REWARD_NAME_CN["Affinity Booster Store Item"],
)

# arbi 派系对齐。
# main.py 导入期就会 `from astrbot.api import ...`，所以先塞一个最小 stub。
import types  # noqa: E402


class _FilterStub:
    EventMessageType = type("X", (), {"ALL": 1, "GROUP_MESSAGE": 2, "PRIVATE_MESSAGE": 3})

    @staticmethod
    def event_message_type(*a, **kw):
        return lambda f: f

    @staticmethod
    def command(*a, **kw):
        return lambda f: f

    @staticmethod
    def platform(*a, **kw):
        return lambda f: f


def _install_astrbot_stub() -> None:
    api = types.ModuleType("astrbot.api")
    api.AstrBotConfig = dict
    api.logger = type(
        "L", (), {m: (lambda *a, **kw: None) for m in ("info", "warning", "error", "debug")}
    )()
    ev = types.ModuleType("astrbot.api.event")
    ev.AstrMessageEvent = object
    ev.MessageChain = list
    ev.filter = _FilterStub()
    mc = types.ModuleType("astrbot.api.message_components")
    mc.Image = mc.Plain = object
    st = types.ModuleType("astrbot.api.star")
    st.Context = object
    st.Star = type("Star", (), {"__init__": lambda self, *a, **kw: None})
    st.register = lambda *a, **kw: lambda cls: cls
    api.event, api.message_components, api.star = ev, mc, st
    root = types.ModuleType("astrbot")
    root.api = api
    sys.modules.update(
        {
            "astrbot": root,
            "astrbot.api": api,
            "astrbot.api.event": ev,
            "astrbot.api.message_components": mc,
            "astrbot.api.star": st,
        }
    )


_install_astrbot_stub()
# 2026-09-28 D3：_arb_faction 别名块随仲裁域迁 core/commands/arbitration.py
from core.commands.arbitration import _arb_faction  # noqa: E402

check(
    "arbi Infestation 对齐官方 Infested",
    _arb_faction({"factionNameZh": "Infestation"}) == "Infested",
    _arb_faction({"factionNameZh": "Infestation"}),
)
check("arbi Grineer 保持英文", _arb_faction({"factionNameZh": "Grineer"}) == "Grineer")
check("arbi 中系派系原样保留", _arb_faction({"factionNameZh": "奥罗金"}) == "奥罗金")


def term_fallback_contract():
    from unittest.mock import patch

    from core import i18n
    from core.game_terms import language_term, term

    spec = i18n.LocaleSpec("tc", "tc", "zh-TW", "繁體中文", (), ("tc",), "zh-hant", "en")
    wrapped = "/lotus/storeitems/types/test/item"
    blueprint = "/lotus/types/test/blueprint"
    template = "/Lotus/Language/Items/BlueprintAndItem"
    view = i18n.LocaleView(
        spec,
        "locale-tc",
        "1.0.1",
        {
            ("asset", wrapped): {"name": "/Test/Template"},
            ("asset", "/lotus/types/test/item"): {"name": "/Test/Second"},
            ("asset", blueprint): {"name": "/Test/Template", "blueprint_result": "/Test/Result"},
            ("asset", "/lotus/types/test/indexed-en"): {"name": "/Test/English"},
        },
        {},
        {},
        frozenset(),
        term_values={
            "/Test/Template": ("測試 |COUNT|", "client_tc", "Test |COUNT|", "client_en"),
            "/Test/Second": ("備用道具", "client_tc", "Spare Item", "client_en"),
            "/Test/Result": ("道具", "client_tc", "Item", "client_en"),
            "/Test/English": ("", "client_tc", "Indexed Name", "client_en"),
            template: ("|ITEM| 藍圖", "client_tc", "|ITEM| Blueprint", "client_en"),
        },
        term_sources={"client_tc": "fixture", "client_en": "fixture", "base_en": "fixture"},
        base_names={"/lotus/types/test/base": "Pack Base"},
    )
    registry = i18n.LocaleRegistry((*i18n.registry().specs.values(), spec), (view,))
    with i18n.use_registry(registry), i18n.use_lang("tc"):
        target = term(wrapped, "name", parameters={"COUNT": 0})
        check(
            "绑定目标语模板，记录词键和来源",
            (
                target.text,
                target.resolved_locale,
                target.source,
                target.source_key,
            )
            == ("測試 0", "tc", "client_tc", "/Test/Template"),
        )
        second = term(wrapped, "name")
        check(
            "缺参后继续查同资产的第二键形",
            (
                second.text,
                second.resolved_locale,
                second.source_key,
            )
            == ("備用道具", "tc", "/Test/Second"),
        )
        bp = term(blueprint, "name")
        check(
            "查完目标语的蓝图结果，再查英文",
            (
                bp.text,
                bp.resolved_locale,
                bp.source_key,
                bp.related_source_keys,
            )
            == ("道具 藍圖", "tc", template, ("/Test/Result",)),
        )
        for path, value, source in (
            ("/lotus/types/test/indexed-en", "Indexed Name", "client_en"),
            ("/lotus/storeitems/types/test/base", "Pack Base", "base_en"),
            ("/lotus/types/items/miscitems/orokincell", "Orokin Cell", "name_en.json"),
            (
                "/lotus/types/recipes/warframerecipes/citrineprimeblueprint",
                "Citrine Prime Blueprint",
                "legacy_term_ids.json",
            ),
        ):
            english = term(path, "name", "en")
            fallback = term(path, "name")
            check(
                "英文地基一致 " + value,
                (fallback.text, fallback.resolved_locale, fallback.source) == (value, "en", source)
                and (english.text, english.source_key) == (fallback.text, fallback.source_key),
            )
        missing = term("asset:/lotus/no_such_asset", "name")
        check(
            "未知身份返回空文本和明确缺失状态",
            (missing.text, missing.resolved_locale, missing.source, missing.fallback_reason)
            == ("", None, "missing", "missing_name"),
        )
        unbound = language_term("/Lotus/Language/Relics/VoidProjectionName")
        check(
            "未绑定模板给出缺参原因",
            unbound.text == ""
            and unbound.resolved_locale is None
            and unbound.fallback_reason == "missing_parameters",
        )
        original = term("/lotus/types/test/raw", "name", official_en="Reviewed Original")
        check(
            "带来源的英文原文位于英文地基末尾",
            (original.text, original.source) == ("Reviewed Original", "official_en"),
        )
        raw = {
            "PrimeVaultTraders": [
                {
                    "Manifest": [
                        {"ItemType": wrapped},
                        {"ItemType": "/lotus/types/test/indexed-en"},
                        {"ItemType": "/lotus/types/test/really-missing"},
                    ]
                }
            ]
        }
        vault = W._parse_prime_vault(raw, 0)
        check(
            "货单命中目标语或英文地基均不计缺名",
            [item["name"] for item in vault["items"][:2]] == ["備用道具", "Indexed Name"]
            and vault["unnamed"] == [vault["items"][2]["name"]],
        )
        # 同键目标语模板不可用时，允许独立的英文绑定直接命中。
        with patch.object(W, "_load_file", return_value={}), i18n.use_lang("en"):
            old = term("/lotus/types/test/indexed-en", "name")
            check("英文模式直接消费已核验英文绑定", old.text == "Indexed Name")


term_fallback_contract()


def protocol3_term_contract():
    from io import BytesIO

    from test_asset_packs import french_locale
    from core import i18n
    from core.asset_packs import PackSnapshot, validate_manifest
    from core.game_terms import term

    row, _, members = french_locale()
    descriptor = validate_manifest({"schema": 1, "packs": [row]})["locale-fr", "1.0.0"]
    snapshot = PackSnapshot("1.0.0", {key: BytesIO(raw) for key, raw in members.items()})
    view = i18n._decode_locale("locale-fr", snapshot, descriptor)
    with i18n.use_registry(i18n.locale_registry((view,))), i18n.use_lang("francais"):
        local = term("MT_SURVIVAL", "name")
        fallback = term("/lotus/types/s5/fallback", "name")
        missing = term("/lotus/types/s5/missing", "name")
        check(
            "协议 3 按目标 ID 查表，保留独立英文回落和明确缺失",
            (
                local.text,
                local.resolved_locale,
                local.source,
                fallback.text,
                fallback.source,
                missing.resolved_locale,
                missing.display(),
            )
            == (
                "Survie",
                "fr",
                "fr_fixture",
                "English fallback",
                "en_fixture",
                None,
                "Nom indisponible",
            )
            and i18n.locale_view("en") is None,
        )


protocol3_term_contract()

if FAILED:
    print(f"\n失败 {len(FAILED)} 项：{FAILED}")
    sys.exit(1)
print("\n全部通过 ✔")
