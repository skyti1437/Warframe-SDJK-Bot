#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从公开 WFCD 快照生成遗物奖励/反查表，并逐条对拍 DE 官方掉落页。

默认 WFCD URL 固定提交；官方页为实时页（打印 SHA256，支持 --official 离线复跑）。
译名复用仓库内官方简中表和已提取的 zh_overrides_items.json，不依赖本机解包。
完整档概率分槽：>20% 常见、>5% 罕见、其余稀有；这不是掉落页的原始 rarity 标签。
安魂沿用原分槽口径，仅报告三方差异，等待裁决（R7）。

用法：python scripts/kb/build_relic_index.py [--src Relics.json] [--official droptables.html]
      python scripts/kb/build_relic_index.py --asset-index [--src Relics.json] [--check]
      [--out-dir core/data] [--dry-run | --check] [--audit-json /tmp/relic-audit.json]
--check 重新生成并逐字节比较遗物正表，差异时非零退出；不写入产物。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.request
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from core.drops import derive_relic_inverse, relic_asset_path  # noqa: E402

WFCD_REF = "d3afbf06ba7f249e8e14c3c1c7433cae81e3fc67"
SRC_URL = f"https://raw.githubusercontent.com/WFCD/warframe-items/{WFCD_REF}/data/json/Relics.json"
OFFICIAL_URL = "https://www.warframe.com/droptables"
ERA_ZH = {
    "Lith": "古纪",
    "Meso": "前纪",
    "Neo": "中纪",
    "Axi": "后纪",
    "Requiem": "安魂",
    "Vanguard": "先锋",
    "Omnia": "全能",
    "Void": "虚空",
}
_ERA_ORDER = list(ERA_ZH.values())
_RELIC_NAME_RE = re.compile(r"^(.+?)\s+(Intact|Exceptional|Flawless|Radiant)$")
CHANCE_RE = re.compile(r"^(.+?)\s+\(([\d.]+)%\)$")


class DropTableParser(HTMLParser):
    """按 h3 id 收集表格行；HTMLParser 负责实体解码和嵌套标签去除。"""

    def __init__(self):
        super().__init__()
        self.sections = defaultdict(list)
        self.section = ""
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "h3":
            self.section = dict(attrs).get("id", "")
        elif tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self.cell = []
        elif tag == "br" and self.cell is not None:
            self.cell.append(" ")

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            if self.row is not None:
                self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if self.section:
                self.sections[self.section].append(self.row)
            self.row = None


def official_sections(html: str) -> dict:
    parser = DropTableParser()
    parser.feed(html)
    return dict(parser.sections)


def read_source(path: Path | None, url: str) -> bytes:
    if path:
        raw = path.read_bytes()
    else:
        req = urllib.request.Request(url, headers={"User-Agent": "warframe-relic-build/1.0"})
        with urllib.request.urlopen(req, timeout=90) as response:
            raw = response.read()
    print(f"来源 {path or url}\n  SHA256 {hashlib.sha256(raw).hexdigest()}")
    return raw


def relic_key(name: str) -> str:
    era, code = name.replace(" Relic", "").split()
    code = code.upper() if re.fullmatch(r"[IVX]+|[A-Za-z]+\d+", code, re.I) else code
    return f"{ERA_ZH[era]} {era} {code}"


def _relic_sort_key(key: str):
    parts = key.split()
    era = _ERA_ORDER.index(parts[0]) if parts[0] in _ERA_ORDER else 99
    code = parts[-1]
    m = re.fullmatch(r"([A-Za-z]+)(\d+)", code)
    return (era, m.group(1) if m else code, int(m.group(2)) if m else 0)


def rarity_of(chance: float) -> str:
    if chance > 20:
        return "常见"
    if chance > 5:
        return "罕见"
    return "稀有"


def parse_official_relics(html: str) -> dict:
    out, current = {}, None
    for row in official_sections(html).get("relicRewards", []):
        if len(row) == 1 and row[0]:
            m = re.fullmatch(r"(.+?) Relic \((Intact|Exceptional|Flawless|Radiant)\)", row[0])
            current = relic_key(m[1]) if m and m[2] == "Intact" and len(m[1].split()) == 2 else None
            if current:
                if current in out:
                    raise ValueError(f"官方完整档重复：{current}")
                out[current] = []
        elif current and len(row) == 2 and (m := CHANCE_RE.fullmatch(row[1])):
            out[current].append((row[0], float(m[2]), m[1]))
    if not out or any(not rows for rows in out.values()):
        raise ValueError("官方遗物表为空或包含空奖励，拒绝覆盖")
    return out


def wfcd_relics(items: list) -> tuple[dict, dict]:
    out, paths = {}, {}
    for item in items:
        for reward in item.get("rewards") or []:
            paths[reward["item"]["name"]] = reward["item"]["uniqueName"].lower()
        m = _RELIC_NAME_RE.fullmatch(item["name"])
        if m and m[2] == "Intact":
            key = relic_key(m[1])
        elif not m and item.get("rewards"):
            key = relic_key(item["name"])
        else:
            continue
        out[key] = [(r["item"]["name"], r["chance"], r["rarity"]) for r in item["rewards"]]
    if not out:
        raise ValueError("WFCD 完整档为空，拒绝覆盖")
    return out, paths


def load_names() -> dict:
    base = ROOT / "core/data/de"
    names = json.loads((base / "name_zh_wfcd.json").read_text(encoding="utf-8"))["names"]
    names.update(json.loads((base / "name_zh.json").read_text(encoding="utf-8")))
    overrides = json.loads(
        Path(__file__).with_name("zh_overrides_items.json").read_text(encoding="utf-8")
    )
    names.update({k.lower(): v for k, v in overrides["items"].items()})
    return names


# 当官方掉落页已上线新 Prime 遗物、但 WFCD Relics.json 尚未发布新路径时的官方基名兜底：
# 所有基名均来自 DE 官方导出 dict.zh.json（Kullervo / 锐铁 / 金璃剑 / 搬运者 Prime / 蛟龙 Prime）。
# 上游 WFCD 更新出完整资产路径后，上方官方路径表自动优先。
OFFICIAL_REWARD_FALLBACK = {
    "Carrier Prime": "搬运者 Prime",
    "Wyrm Prime": "蛟龙 Prime",
    "Kullervo Prime Blueprint": "Kullervo Prime 蓝图",
    "Kullervo Prime Chassis Blueprint": "Kullervo Prime 机体蓝图",
    "Kullervo Prime Neuroptics Blueprint": "Kullervo Prime 头部神经光元蓝图",
    "Kullervo Prime Systems Blueprint": "Kullervo Prime 系统蓝图",
    "Rauta Prime Blueprint": "锐铁 Prime 蓝图",
    "Rauta Prime Barrel": "锐铁 Prime 枪管",
    "Rauta Prime Receiver": "锐铁 Prime 枪机",
    "Rauta Prime Stock": "锐铁 Prime 枪托",
    "Vitrica Prime Blueprint": "金璃剑 Prime 蓝图",
    "Vitrica Prime Blade": "金璃剑 Prime 刀刃",
    "Vitrica Prime Handle": "金璃剑 Prime 握柄",
}


def translated(name: str, paths: dict, names: dict, *, quantity: bool = True) -> str:
    # 上游数量前缀不属于物品路径；同一路径的 1/2 张 Forma 蓝图必须分键。
    m = re.fullmatch(r"(\d+)X\s+(.+)", name)
    base_name = m[2] if m else name
    path = paths.get(name) or paths.get(base_name)
    zh = names.get(path)
    if path and path.endswith("blueprint"):
        component = names.get(path.removesuffix("blueprint") + "component")
        if component and " Prime " in component:
            zh = component + "蓝图"
    if zh and name.endswith("Neuroptics Blueprint"):
        zh = re.sub(r"头盔\s*蓝图$", "头部神经光元蓝图", zh)
    if not zh:
        zh = OFFICIAL_REWARD_FALLBACK.get(base_name)
    if not zh:
        raise ValueError(f"缺少官方简中译名：{name}（{path}）")
    return f"{m[1]}X {zh}" if m and quantity else zh


def slots_of(rows: list, paths: dict, names: dict, key: str) -> dict:
    slots = defaultdict(list)
    for name, chance, _label in rows:
        nm = translated(name, paths, names, quantity=not key.startswith("安魂 "))
        slots[rarity_of(chance)].append((-chance, nm))
    return {r: [nm for _c, nm in sorted(slots[r])] for r in ("常见", "罕见", "稀有") if slots[r]}


def build(items: list, html: str, names: dict) -> tuple[dict, dict, dict]:
    wfcd, paths = wfcd_relics(items)
    official = parse_official_relics(html)
    conflicts = {
        k: {"wfcd": wfcd.get(k), "official": official.get(k)}
        for k in sorted(wfcd.keys() | official.keys(), key=_relic_sort_key)
        if sorted(wfcd.get(k, [])) != sorted(official.get(k, []))
    }
    index = {}
    for key in sorted(wfcd.keys() | official.keys(), key=_relic_sort_key):
        # 安魂维持既有概率分槽，R7 的原始标签分歧仅进审计文件。
        rows = wfcd.get(key) if key.startswith("安魂 ") else official.get(key, wfcd.get(key))
        if not rows:
            raise ValueError(f"缺少奖励：{key}")
        if not key.startswith("安魂 ") and len(rows) != 6:
            raise ValueError(f"普通遗物必须有 6 个奖励：{key} = {len(rows)}")
        index[key] = slots_of(rows, paths, names, key)
    inverse = derive_relic_inverse(index)
    comparable = {k: slots_of(v, paths, names, k) for k, v in official.items()}
    audit = {
        "official_total": len(official),
        "wfcd_total": len(wfcd),
        "conflicts": conflicts,
        "official_missing": sorted(wfcd.keys() - official.keys(), key=_relic_sort_key),
        "official_slots": comparable,
        "requiem": {
            k: {"official": official.get(k), "wfcd": v, "generated": index[k]}
            for k, v in wfcd.items()
            if k.startswith("安魂 ")
        },
    }
    return index, inverse, audit


def bounty_term_ids(html, data):
    from core.formatters import _POOL_FIXED_EN, _build_pool_en_rev, _pool_name_en

    sections = official_sections(html)
    official = {
        row[1]
        for key in (
            "cetusRewards",
            "solarisRewards",
            "deimosRewards",
            "zarimanRewards",
            "entratiLabRewards",
            "hexRewards",
        )
        for row in sections.get(key, ())
        if len(row) == 3 and CHANCE_RE.fullmatch(row[2])
    }
    tables = {
        f"{stem}_{lang}.json": json.loads((data / f"{stem}_{lang}.json").read_bytes())
        for stem in ("name", "languages")
        for lang in ("zh", "en")
    }
    reverse = _build_pool_en_rev(tables.__getitem__)
    keys_by_pair = defaultdict(list)
    for namespace, stem in (("asset", "name"), ("language_key", "languages")):
        zh, en = (tables[f"{stem}_{lang}.json"] for lang in ("zh", "en"))
        for key in sorted(zh.keys() & en.keys()):
            if namespace == "language_key" and not key.startswith("/Lotus/Language/"):
                continue
            if isinstance(zh[key], str) and isinstance(en[key], str):
                compact = re.sub(r"[\s·・]", "", zh[key]).casefold()
                keys_by_pair[compact, en[key]].append((namespace, key))

    pools = json.loads((data.parent / "bounty_pools.json").read_bytes())

    def names(value):
        if isinstance(value, dict):
            for row in value.values():
                yield from names(row)
        elif isinstance(value, list):
            for item in value:
                yield (
                    re.sub(r"^(?:[\d,]+\s*[×x]\s*|[\d,]+\s+)", "", item.strip().lstrip("★▣"))
                    .split("×", 1)[0]
                    .strip()
                )

    # 旧池保留部分战甲的英文名，只翻译部件类型。用 DE 赏金行确认完整名称。
    components = {"头部神经光元": " Neuroptics", "机体": " Chassis", "系统": " Systems"}
    blueprint = re.compile(r"([A-Za-z0-9][A-Za-z0-9 -]*?)\s*(头部神经光元|机体|系统)?蓝图")
    out = {}
    for old in sorted(set(names(pools)) | _POOL_FIXED_EN.keys()):
        english = _pool_name_en(old, reverse=reverse)
        if english == old:
            match = blueprint.fullmatch(old)
            if not match:
                continue
            english = f"{match[1]}{components.get(match[2], '')} Blueprint"
            if english not in official:
                continue
        norm = re.sub(r"[\s·・]", "", old).casefold()
        keys = keys_by_pair[norm, english]
        row = {}
        for kind in ("asset", "language_key"):
            hits = [key for identity, key in keys if identity == kind]
            if len(hits) == 1:
                row[kind] = hits[0]
        if english in official or keys:
            row["official_en"] = english
            if english in official:
                row["de_drop"] = True
        if row:
            out[old] = row
    return out


def relic_asset_index(items):
    """每个 DE 遗物资产基路径只能对应一个英文纪元与代号。"""
    index = {}
    label = re.compile(r"(Lith|Meso|Neo|Axi|Requiem|Vanguard|Omnia) ([A-Z]+[0-9]+|[IVX]+|Eterna)")
    for item in items:
        path, quality = relic_asset_path(item["uniqueName"])
        name = item["name"]
        if quality:
            suffix = f" {quality}"
            if not name.endswith(suffix):
                continue
            name = name.removesuffix(suffix)
        else:
            name = name.removesuffix(" Relic")
        if not (path and label.fullmatch(name)):
            continue
        key = name.lower()
        if index.setdefault(path, key) != key:
            raise ValueError(f"同一遗物资产有不同身份：{path}")
    return dict(sorted(index.items()))


def legacy_term_ids(index, items, html, names, sources):
    """从实际旧槽位和对应的官方掉落行连接身份。"""
    data = ROOT / "core/data/de"
    en = json.loads((data / "languages_en.json").read_bytes())
    zh = json.loads((data / "languages_zh.json").read_bytes())
    by_text = defaultdict(set)

    def norm(text):
        return re.sub(r"[\s·]", "", text).casefold()

    for key in en.keys() & zh.keys():
        if key.startswith("/Lotus/Language/"):
            by_text[norm(zh[key]), norm(en[key])].add(key)

    by_english = defaultdict(set)
    for item in items:
        for reward in item.get("rewards") or ():
            row = reward["item"]
            by_english[row["name"]].add(row["uniqueName"].lower())
    _, paths = wfcd_relics(items)
    evidence = defaultdict(set)
    for relic, rows in parse_official_relics(html).items():
        for english, chance, label in rows:
            old = translated(english, paths, names, quantity=not relic.startswith("安魂 "))
            if old in index.get(relic, {}).get(rarity_of(chance), []):
                evidence[old].add((english, relic, chance, label))

    rows, ledger = {}, {}
    for old in derive_relic_inverse(index):
        proven = sorted(evidence[old])
        variants = set()
        for english, *_ in proven:
            match = re.match(r"^(\d+)X\s+(.+)$", english)
            base = match[2] if match else english
            qty = int(match[1]) if match else 1
            asset_ids = by_english.get(english) or by_english.get(base) or {None}
            for path in asset_ids:
                variants.add((path, base, qty))
        row = {}
        if len(variants) == 1:
            path, english, qty = variants.pop()
            keys = by_text[norm(re.sub(r"^\d+X\s+", "", old)), norm(english)]
            if path:
                row["asset"] = path
            if len(keys) == 1:
                row["language_key"] = next(iter(keys))
            row["official_en"] = english
            if qty != 1:
                row["quantity"] = qty
            kind = "language_key" if "language_key" in row else "asset" if path else "official_en"
        elif variants:
            kind = "ambiguous"
            row["ambiguous"] = sorted(variants, key=lambda x: (x[0] or "", x[1], x[2]))
        else:
            kind = "missing"
            row["missing"] = True
        rows[old] = row
        ledger[old] = {"kind": kind, "identity": row, "de_rows": proven}
    return (
        {
            "schema": 1,
            "source": sources,
            "rewards": rows,
            "bounty_aliases": bounty_term_ids(html, data),
        },
        {
            "counts": {
                kind: sum(row["kind"] == kind for row in ledger.values())
                for kind in ("asset", "language_key", "official_en", "ambiguous", "missing")
            },
            "rows": ledger,
        },
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src", type=Path, help="WFCD Relics.json（默认固定提交 URL）")
    ap.add_argument("--official", type=Path, help="DE 掉落页 HTML（默认实时 URL）")
    ap.add_argument("--out-dir", type=Path, default=ROOT / "core/data")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--check", action="store_true")
    args_mode = ap.add_mutually_exclusive_group()
    args_mode.add_argument(
        "--asset-index", action="store_true", help="更新 drops.json 的遗物资产路径索引"
    )
    args_mode.add_argument(
        "--legacy-ids", action="store_true", help="只写旧数据身份映射，保留遗物正表"
    )
    ap.add_argument("--audit-json", type=Path, help="另存完整对拍/冲突清单（不属于运行期表）")
    args = ap.parse_args()
    raw = read_source(args.src, SRC_URL)
    if args.asset_index:
        path = args.out_dir / "drops.json"
        before = path.read_text(encoding="utf-8")
        drops = json.loads(before)
        drops["relic_assets"] = relic_asset_index(json.loads(raw))
        after = json.dumps(drops, ensure_ascii=False, separators=(",", ":"))
        print(
            f"遗物资产索引 {len(drops['relic_assets'])} 条，原料 SHA-256 {hashlib.sha256(raw).hexdigest()}"
        )
        if args.check:
            return int(before != after)
        if not args.dry_run:
            path.write_text(after, encoding="utf-8")
        return 0
    page = read_source(args.official, OFFICIAL_URL)
    index, inverse, audit = build(json.loads(raw), page.decode("utf-8"), load_names())
    audit["sources"] = {
        "wfcd": SRC_URL,
        "official": OFFICIAL_URL,
        "wfcd_sha256": hashlib.sha256(raw).hexdigest(),
        "official_sha256": hashlib.sha256(page).hexdigest(),
    }
    old_path = args.out_dir / "relic_index.json"
    old = json.loads(old_path.read_text(encoding="utf-8")) if old_path.exists() else {}
    changed = {k: {"before": old.get(k), "after": v} for k, v in index.items() if old.get(k) != v}
    audit["changed"] = changed
    audit["official_before_equal"] = sum(
        old.get(k) == v for k, v in audit["official_slots"].items()
    )
    audit["official_after_equal"] = sum(
        index.get(k) == v for k, v in audit["official_slots"].items()
    )
    print(f"遗物 {len(old)} → {len(index)}；奖励变更 {len(changed)}；部件 {len(inverse)}")
    print(
        f"官方对拍 {audit['official_total']}：原表一致 {audit['official_before_equal']}；"
        f"生成后一致 {audit['official_after_equal']}；两源冲突 {len(audit['conflicts'])}"
    )
    for key, conflict in audit["conflicts"].items():
        print(f"  两源冲突 {key}：{conflict}")
    print("  修正清单：" + "、".join(changed))
    if args.legacy_ids:
        if not old:
            raise ValueError(old_path)
        ids, ledger = legacy_term_ids(
            old, json.loads(raw), page.decode("utf-8"), load_names(), audit["sources"]
        )
        audit["legacy_term_ids"] = ledger
        print(ledger["counts"])
        ids_path = args.out_dir / "legacy_term_ids.json"
        ids_text = json.dumps(ids, ensure_ascii=False, separators=(",", ":")) + "\n"
        if args.check and (
            not ids_path.is_file() or ids_path.read_text(encoding="utf-8") != ids_text
        ):
            return 1
        if not args.dry_run and not args.check:
            ids_path.write_text(ids_text, encoding="utf-8")
    if args.audit_json:
        args.audit_json.write_text(
            json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    if args.legacy_ids:
        return 0
    path = args.out_dir / "relic_index.json"
    text = json.dumps(index, ensure_ascii=False, indent=1)
    equal = path.is_file() and path.read_text(encoding="utf-8") == text
    if args.check:
        print(f"{'✓' if equal else '✗'} --check {path.name}")
    elif not args.dry_run:
        args.out_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return 0 if not args.check or equal else 1


if __name__ == "__main__":
    raise SystemExit(main())
