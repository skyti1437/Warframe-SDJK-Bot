# -*- coding: utf-8 -*-
"""``core/data_registry.py``（随包数据登记表与统一健康判据）回归测试，**不联网**。

覆盖：登记覆盖度（Git 跟踪或独立源码包中的 JSON 都在册）/ 字段与枚举 /
生产器路径真实存在 / 三组（damage·drops_relics·names_zh）来源与生产器非空 /
点路径能取到值 / max_age 有天数与内容时间、rotating 有 check /
``evaluate`` 的 unregistered·missing·unknown·坏 JSON·过期判定（固定 now）/
反向验证（source 改 None ⇒ unknown，永不为 ok）。

风格照 ``tests/test_check_runner.py``：只用 ``check(...)`` 计数，跑法
``python tests/test_data_registry.py``（退出码非零 = 有失败）。
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch as _patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import asset_packs as AP  # noqa: E402
from core import data_registry as DR  # noqa: E402
from scripts.make_market_zip import _git_environment  # noqa: E402

DATA = ROOT / "core" / "data"
DETAIL_GROUPS = ("damage", "drops_relics", "names_zh")
REQUIRED_KEYS = (
    "group",
    "producer",
    "source",
    "source_rev",
    "observed",
    "policy",
    "max_age_days",
    "readers",
    "override",
    "risk",
    "game_version",
    "tracked",
    "oss",
    "check",
    "note",
)

fails = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global fails
    if cond:
        print(f"[PASS] {name}")
    else:
        fails += 1
        print(f"[FAIL] {name}  {detail}")


def _tmpdir() -> Path:
    return Path(tempfile.mkdtemp(prefix="wf_registry_"))


def _write(d: Path, rel: str, obj) -> None:
    p = d / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def _row(rows, key):
    return next((r for r in rows if r["file"] == key), None)


def _tree_md5(root: Path) -> dict:
    """目录下每个文件的 md5（相对路径 → 摘要）：验证账本**只读**。"""
    return {
        p.relative_to(root).as_posix(): hashlib.md5(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


# ------------------------------------------------------------------ ① 覆盖度
json_files = sorted(p for p in DR._iter_candidates(DATA, None) if p.endswith(".json"))
missing_reg = [f for f in json_files if f not in DR.REGISTRY]
check(
    f"实际核对 {len(json_files)} 个数据 JSON，包含别名表且全部已登记",
    "aliases.json" in json_files and not missing_reg,
    str(missing_reg),
)
check("登记表键数 ≥ 60 JSON + 资产 + 运行期缓存", len(DR.REGISTRY) >= 64, str(len(DR.REGISTRY)))

retired_seeds = {
    f"{base}{suffix}.json"
    for base in ("portable_reference_builds", "portable_trait_matrix")
    for suffix in ("", "_overguard", "_shield")
} | {"riven_reroll_comparisons.json"}
remaining_seeds = {
    "portable_display_names.json",
    "riven_weapon_index.json",
    "weapons_stats.json",
    "mods_stats.json",
    "arcanes_stats.json",
    "enemies.json",
    "evolutions.json",
    "incarnon_forms.json",
    "weapon_attacks.json",
    "weapon_deployments.json",
    "stances_stats.json",
    "de/loadout_tc_names.json",
}
with tempfile.TemporaryDirectory() as _runtime:
    for key in sorted(retired_seeds):
        check(
            f"离线表已移出登记和包内回退：{key}",
            key not in DR.REGISTRY
            and not (DATA / key).exists()
            and DR.paths.read_path(key, root=Path(_runtime)) == Path(_runtime) / key,
        )
    for key in sorted(remaining_seeds):
        check(
            f"显示或基础数据仍登记且可从包内读取：{key}",
            key in DR.REGISTRY
            and (DATA / key).is_file()
            and DR.paths.read_path(key, root=Path(_runtime)) == DATA / key,
        )

# 公开包不含私有工具或私有数据，缺少这些文件时按公开包规则校验。
IN_OSS = not (ROOT / "dist" / "sync_opensource.py").exists()

absent = []
for key, meta in DR.REGISTRY.items():
    if "*" in key or not meta.get("tracked", True):
        continue
    if not (DATA / key).exists():
        if not meta.get("oss", True) and IN_OSS:
            print(f"[SKIP] {key} 开源包不随附（oss=False）")
            continue
        absent.append(key)
check("登记的必备非通配文件都在场", not absent, str(absent))

# 运行期缓存（tracked=False）应被 .gitignore 忽略、不随包
check(
    "两个运行期缓存 tracked=False",
    DR.REGISTRY["wm_ranks.json"]["tracked"] is False
    and DR.REGISTRY["riven_weekly.json"]["tracked"] is False,
)
check(
    "字体/图标用通配键且为静态资源",
    DR.REGISTRY["fonts/*"]["policy"] == "static_asset"
    and DR.REGISTRY["icons/**"]["policy"] == "static_asset",
)

asset_meta = DR.REGISTRY[AP.MANIFEST]
asset_descriptors = AP.parse_manifest((DATA / AP.MANIFEST).read_bytes())
check(
    "资产清单为必备高风险随包静态数据",
    (
        asset_meta["group"],
        asset_meta["producer"],
        asset_meta["policy"],
        asset_meta["override"],
        asset_meta["risk"],
    )
    == ("asset", "scripts/build_asset_packs.py", "static_asset", "seed_only", "high")
    and asset_meta["readers"] == ["core/asset_packs.py"],
)
check(
    "资产清单登记四种资产包的八个版本及对应发行地址",
    {key: desc.download_urls for key, desc in asset_descriptors.items()}
    == {
        (pack, version): (f"{AP.OFFICIAL_BASE}/{release}/{pack}-{version}.zip",)
        for pack, version, release in (
            ("fonts-sc-enhanced", "1.0.0", "assets-v1.0.0"),
            ("wiki-intro", "1.0.0", "assets-v1.0.0"),
            ("locale-tc", "1.0.0", "assets-v1.1.0"),
            ("locale-tc", "1.0.1", "assets-v1.1.1"),
            ("locale-tc", "1.1.0", "assets-v1.2.0"),
            ("fonts-tc", "1.0.0", "assets-v1.1.0"),
            ("wiki-intro", "1.0.1", "assets-v1.2.1"),
            ("locale-tc", "1.1.1", "assets-v1.2.1"),
        )
    },
)

# ------------------------------------------------------------------ ② 字段与枚举
bad_fields, bad_enums, bad_producer = [], [], []
for key, meta in DR.REGISTRY.items():
    for k in REQUIRED_KEYS:
        if k not in meta:
            bad_fields.append(f"{key}:{k}")
    if meta.get("group") not in DR.GROUPS:
        bad_enums.append(f"{key}.group={meta.get('group')}")
    if meta.get("policy") not in DR.POLICIES:
        bad_enums.append(f"{key}.policy={meta.get('policy')}")
    if meta.get("override") not in DR.OVERRIDES:
        bad_enums.append(f"{key}.override={meta.get('override')}")
    if meta.get("risk") not in DR.RISKS:
        bad_enums.append(f"{key}.risk={meta.get('risk')}")
    if not isinstance(meta.get("tracked"), bool):
        bad_enums.append(f"{key}.tracked")
    if not isinstance(meta.get("readers"), list):
        bad_enums.append(f"{key}.readers")
    producer = meta.get("producer")
    if producer not in (None, "manual", "runtime") and not (ROOT / str(producer)).exists():
        if IN_OSS:
            print(f"[SKIP] {key} 的生产器 {producer} 不进开源包")
        else:
            bad_producer.append(f"{key} -> {producer}")
    if not isinstance(meta.get("oss"), bool):
        bad_enums.append(f"{key}.oss")
check("每条字段齐全", not bad_fields, str(bad_fields[:5]))
check("group/policy/override/risk 取值在枚举内", not bad_enums, str(bad_enums[:5]))
check("producer 非 manual/runtime 时脚本路径真实存在", not bad_producer, str(bad_producer))

# ------------------------------------------------------------------ ③ 三组必填 + 点路径
no_src, bad_dig, no_age, no_check = [], [], [], []
for key, meta in DR.REGISTRY.items():
    if meta["group"] in DETAIL_GROUPS and (
        meta.get("source") is None or meta.get("producer") is None
    ):
        no_src.append(key)
    if meta["policy"] == "max_age":
        if meta.get("max_age_days") is None or meta.get("observed") is None:
            no_age.append(key)
    if meta["policy"] == "rotating" and not meta.get("check"):
        no_check.append(key)
    if "*" in key:
        continue
    try:
        obj = json.loads((DATA / key).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        continue
    for field in ("source_rev", "observed"):
        path = meta.get(field)
        if path is None:
            continue
        val = DR._dig(obj, path)
        if (
            key in ("rotations.json", "de/acrichis_week.json", "de/natahgasa_week.json")
            and field == "observed"
            and val is None
        ):
            # 包内按设计不含动态快照；运行期仍保留此观察字段。
            continue
        if val is None or val == "":
            bad_dig.append(f"{key}.{field}={path}")
check("damage/drops_relics/names_zh 三组 source 与 producer 均非空", not no_src, str(no_src))
with tempfile.TemporaryDirectory() as _root:
    _dir = Path(_root)
    (_dir / "baro_history.json").write_text(json.dumps({"visits": ["坏日期"]}))
    _history = next(
        row for row in DR.evaluate(_dir, tracked_files=[]) if row["file"] == "baro_history.json"
    )
    check(
        "奸商末次日期无效，登记表标为无法判定",
        _history["status"] == "unknown" and "末次到访日期" in _history["detail"],
    )
check("source_rev / observed 点路径真能取到非空值", not bad_dig, str(bad_dig))
check("max_age 条目都有 max_age_days 与 observed", not no_age, str(no_age))
check("rotating 条目都有 check", not no_check, str(no_check))
check(
    "unused 条目注明了 grep 结论",
    all("grep" in m["note"] for k, m in DR.REGISTRY.items() if m["policy"] == "unused"),
)

# ------------------------------------------------------------------ ④ 工具
check("_dig 点路径取值", DR._dig({"a": {"b": {"c": 1}}}, "a.b.c") == 1)
check("_dig 缺层返回 None", DR._dig({"a": {}}, "a.b.c") is None)
check("_dig 非对象返回 None", DR._dig([1, 2], "0") is None)

# ------------------------------------------------------------------ ⑤ evaluate
NOW = datetime(2026, 2, 1, tzinfo=timezone.utc)
_tmp: list[Path] = []

# 真实包内种子：完整（无未登记 / 缺文件）、状态都在枚举内
real = DR.evaluate(DATA, NOW)
check(
    "真实种子：无未登记 / 缺文件",
    DR.integrity_problems(real) == [],
    str(DR.integrity_problems(real)),
)
check("真实种子：状态都在枚举内", all(r["status"] in DR.STATUSES for r in real))
check("真实种子：行数与登记表一致", len(real) == len(DR.REGISTRY), str(len(real)))
check(
    "已知来源的行不会退化成 unknown",
    all(
        not (
            r["status"] == "unknown"
            and DR.REGISTRY[r["file"]].get("source")
            and DR.REGISTRY[r["file"]].get("producer")
        )
        for r in real
        if r["file"] in DR.REGISTRY
    ),
)

# —— unregistered / missing ——
d1 = _tmpdir()
_tmp.append(d1)
_write(d1, "zzz_new.json", {"x": 1})
rows = DR.evaluate(d1, NOW, tracked_files=["zzz_new.json"])
r = _row(rows, "zzz_new.json")
check("未登记文件 ⇒ unregistered", r is not None and r["status"] == "unregistered", str(r))
check(
    "integrity_problems 列出未登记",
    any("zzz_new.json" in p for p in DR.integrity_problems(rows)),
    str(DR.integrity_problems(rows)),
)
rows = DR.evaluate(d1, NOW, tracked_files=[])
r = _row(rows, "weapons_stats.json")
check("tracked=True 但不在场 ⇒ missing", r is not None and r["status"] == "missing", str(r))
check(
    "integrity_problems 列出缺文件",
    any("weapons_stats.json" in p for p in DR.integrity_problems(rows)),
    str(DR.integrity_problems(rows)),
)

with tempfile.TemporaryDirectory() as directory:
    seed = Path(directory) / "seed"
    run = Path(directory) / "run"
    for subdir in ("icons/polarity", "fonts/nested"):
        (seed / subdir).mkdir(parents=True)
    for key, asset in (("icons/**", "icons/polarity/icon.png"), ("fonts/*", "fonts/subset.otf")):
        (seed / asset).with_name("._" + Path(asset).name).write_bytes(b"metadata")
        check(
            f"{key} 只有目录和元数据时应报缺文件",
            DR._eval_one(key, DR.REGISTRY[key], seed, NOW)["status"] == "missing",
        )
        (seed / asset).write_bytes(b"asset")
        check(
            f"{key} 含匹配文件时通过",
            DR._eval_one(key, DR.REGISTRY[key], seed, NOW)["status"] == "no_ttl",
        )

    key = "mods_stats.json"
    (seed / key).mkdir()
    check(
        "同名目录不能充当种子文件",
        DR._eval_one(key, DR.REGISTRY[key], seed, NOW)["status"] == "missing",
    )
    (seed / key).rmdir()
    candidates = ["de/._extra/table.json", "._extra.json", "extra.json"]
    check(
        "登记核对保留常规未登记表并排除各层元数据",
        DR._iter_candidates(seed, candidates) == ["extra.json"],
    )
    _write(seed, key, {})
    row = _row(DR.ledger(run, seed), key)
    check(
        "无副本时损坏的静态种子列入待处理",
        row["verdict"] == "seed_invalid" and DR.ledger_problems([row]) == [row],
    )
    key = "de/wiki_disp.json"
    _write(seed, key, {"snapshot": "seed"})
    _write(run, key, {"snapshot": "copy"})
    original = run / key
    stamp = original.stat()
    check("运行副本初次解析成功", _row(DR.ledger(run, seed), key)["run"]["valid"])
    replacement = original.with_suffix(".new")
    replacement.write_bytes(b"!" * stamp.st_size)
    os.utime(replacement, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    replacement.replace(original)
    row = _row(DR.ledger(run, seed), key)
    check(
        "同大小同时间的原子替换重新判定实际回退",
        row["active"] == "seed" and row["reason_code"] == "run_json_fallback",
    )
    original.unlink()
    original.mkdir()
    with _patch.object(DR.paths, "_RUN", run), _patch.object(DR.paths, "PKG_DATA", seed):
        row = _row(DR.ledger(run, seed), key)
        check(
            "副本是目录时账本与实际选择的种子一致",
            row["active"] == "seed" and DR.paths.read_path(key) == seed / key,
        )

# —— 非 git 目录回退 rglob（含 _cache 排除）——
d2 = _tmpdir()
_tmp.append(d2)
_write(d2, "sub/zzz.json", {})
_write(d2, "_cache/big.json", {})
rows = DR.evaluate(d2, NOW)
check(
    "非 git 目录回退 rglob 也能发现未登记",
    any(r["file"].endswith("zzz.json") and r["status"] == "unregistered" for r in rows),
    str([r["file"] for r in rows if r["status"] == "unregistered"]),
)
check("_cache/ 目录被排除", not any("_cache" in r["file"] for r in rows))

# 源码 ZIP 可能解压到另一个项目的忽略目录，Git 查询成功也可能得到空清单。
with (
    _patch.dict(os.environ, _git_environment(), clear=True),
    tempfile.TemporaryDirectory() as sandbox,
):
    outer = Path(sandbox)
    subprocess.run(["git", "init", "-q"], cwd=outer, check=True)
    (outer / ".gitignore").write_text("build/\n", encoding="utf-8")
    subprocess.run(["git", "add", ".gitignore"], cwd=outer, check=True)
    nested = outer / "build" / "plugin" / "core" / "data"
    for name in ("sub/new.json", "_cache/local.json", "wm_ranks.json"):
        _write(nested, name, {})
    check(
        "源码解压在外层仓库的忽略目录，仍能发现未登记文件并排除运行缓存",
        DR._iter_candidates(nested, None) == ["sub/new.json"],
    )
    _write(outer, "src/aliases.json", {})
    _write(outer, "src/untracked.json", {})
    subprocess.run(["git", "add", "src/aliases.json"], cwd=outer, check=True)
    check(
        "子目录有 Git 跟踪数据时仍以跟踪文件为准",
        DR._iter_candidates(outer / "src", None) == ["aliases.json"],
    )

# —— max_age：过期 / 未过期 / 无内容时间 / 坏 JSON ——
d3 = _tmpdir()
_tmp.append(d3)
_write(d3, "arb_ratings.json", {"_updated": "2026-01-01"})
r = _row(DR.evaluate(d3, NOW, tracked_files=["arb_ratings.json"]), "arb_ratings.json")
check("max_age 过期 ⇒ stale", r is not None and r["status"] == "stale", str(r))
_write(d3, "arb_ratings.json", {"_updated": "2026-01-25"})
r = _row(DR.evaluate(d3, NOW, tracked_files=["arb_ratings.json"]), "arb_ratings.json")
check("max_age 未过期 ⇒ ok", r is not None and r["status"] == "ok", str(r))
_write(d3, "arb_ratings.json", {})
r = _row(DR.evaluate(d3, NOW, tracked_files=["arb_ratings.json"]), "arb_ratings.json")
check(
    "max_age 取不到内容时间 ⇒ unknown（不是 ok）",
    r is not None and r["status"] == "unknown" and "没有内容时间" in r["detail"],
    str(r),
)
(d3 / "arb_ratings.json").write_text("{坏", encoding="utf-8")
try:
    r = _row(DR.evaluate(d3, NOW, tracked_files=["arb_ratings.json"]), "arb_ratings.json")
    ok = r is not None and r["status"] == "unknown"
except Exception as exc:  # noqa: BLE001
    ok, r = False, repr(exc)
check("坏 JSON 不抛，只让该行 unknown", ok, str(r))
(d3 / "rotations.json").write_text("{坏", encoding="utf-8")
try:
    r = _row(DR.evaluate(d3, NOW, tracked_files=["rotations.json"]), "rotations.json")
    ok = r is not None and r["status"] == "stale"
except Exception as exc:  # noqa: BLE001
    ok, r = False, repr(exc)
check("坏 JSON 的 rotating ⇒ stale（不抛）", ok, str(r))

# —— rotating：expiry / valence ——
_write(d3, "de/acrichis_week.json", {"expiry": "2026-01-01T00:00:00+00:00"})
r = _row(DR.evaluate(d3, NOW, tracked_files=["de/acrichis_week.json"]), "de/acrichis_week.json")
check("rotating expiry 已过 ⇒ stale", r is not None and r["status"] == "stale", str(r))
_write(
    d3,
    "de/acrichis_week.json",
    {"expiry": "2026-03-01T00:00:00+00:00", "items": [{"name": "商品", "price": 10}]},
)
r = _row(DR.evaluate(d3, NOW, tracked_files=["de/acrichis_week.json"]), "de/acrichis_week.json")
check("周常货单错误延长一个月 ⇒ stale", r is not None and r["status"] == "stale", str(r))
_write(
    d3,
    "de/acrichis_week.json",
    {"expiry": "2026-02-02T00:00:00+00:00", "items": [{"name": "商品", "price": 10}]},
)
r = _row(DR.evaluate(d3, NOW, tracked_files=["de/acrichis_week.json"]), "de/acrichis_week.json")
check("rotating 本周 expiry 未到 ⇒ ok", r is not None and r["status"] == "ok", str(r))

_rot = {
    "tenet": {
        "epoch": "2026-01-01T00:00:00+00:00",
        "period_hours": 96,
        "valence_snapshot": "2026-01-31T00:00:00+00:00",
    },
    "coda": {
        "epoch": "2026-01-01T00:00:00+00:00",
        "period_hours": 96,
        "valence_snapshot": "2026-01-31T00:00:00+00:00",
    },
}
# 仅名称骨架取自静态名单；元素/加成使用合成值，不依赖随包动态快照。
_runtime_names = {
    "tenet": [
        {"en": "Tenet Agendus", "cn": "信条·集议"},
        {"en": "Tenet Exec", "cn": "信条·枢密"},
        {"en": "Tenet Ferrox", "cn": "信条·铁晶磁轨炮"},
        {"en": "Tenet Grigori", "cn": "信条·格里高利"},
        {"en": "Tenet Livia", "cn": "信条·莉薇娅"},
    ],
    "coda": [
        [
            {"en": "Coda Hema", "cn": "终幕·血肢"},
            {"en": "Coda Sporothrix", "cn": "终幕·孢丝感染枪"},
            {"en": "Coda Catabolyst", "cn": "终幕·异化者"},
            {"en": "Coda Pox", "cn": "终幕·脓痘"},
            {"en": "Dual Coda Torxica", "cn": "终幕·孢蚀双枪"},
            {"en": "Coda Mire", "cn": "终幕·米尔"},
            {"en": "Coda Motovore", "cn": "终幕·噬轮"},
        ],
        [
            {"en": "Coda Bassocyst", "cn": "终幕·低音爆囊"},
            {"en": "Coda Bubonico", "cn": "终幕·横痃重炮"},
            {"en": "Coda Synapse", "cn": "终幕·突触生化枪"},
            {"en": "Coda Tysis", "cn": "终幕·啐沫者"},
            {"en": "Coda Caustacyst", "cn": "终幕·灼蚀变体镰"},
            {"en": "Coda Hirudo", "cn": "终幕·蚂蟥"},
            {"en": "Coda Pathocyst", "cn": "终幕·病囊飞刃"},
        ],
    ],
}
_rot["tenet"].update(
    {
        "mode": "refresh_only",
        "items": [{**row, "element": "Heat", "bonus": 40} for row in _runtime_names["tenet"]],
    }
)
_rot["coda"].update(
    {
        "mode": "batch_cycle",
        "anchor_idx": 0,
        "batch_label": ["A", "B"],
        "batches": [
            [{**row, "element": "Heat", "bonus": 40} for row in group]
            for group in _runtime_names["coda"]
        ],
    }
)
_write(d3, "rotations.json", _rot)
r = _row(DR.evaluate(d3, NOW, tracked_files=["rotations.json"]), "rotations.json")
check("rotating valence 在本轮窗口 ⇒ ok", r is not None and r["status"] == "ok", str(r))
_rot["tenet"]["valence_snapshot"] = "2026-01-02T00:00:00+00:00"
_write(d3, "rotations.json", _rot)
r = _row(DR.evaluate(d3, NOW, tracked_files=["rotations.json"]), "rotations.json")
check("rotating valence 早于窗口起点 ⇒ stale", r is not None and r["status"] == "stale", str(r))

_rot["tenet"]["valence_snapshot"] = "2026-01-31T00:00:00+00:00"
del _rot["tenet"]["items"][0]["bonus"]
_write(d3, "rotations.json", _rot)
r = _row(DR.evaluate(d3, NOW, tracked_files=["rotations.json"]), "rotations.json")
check("运行期新快照但缺单个值仍报警", r["status"] == "stale", str(r))
_rot["tenet"]["items"][0]["bonus"] = 40

# ------------------------------------------------------------------ ⑥ 反向验证
with tempfile.TemporaryDirectory() as _cache_dir:
    _root = Path(_cache_dir)
    _run = _root / "run"
    _run.mkdir()
    _table = _run / "probe.json"
    _seed_path = _root / "probe.json"
    _seed_path.write_text('{"v":0}')
    _table.write_text('{"v":1}')
    _stamp = _table.stat()
    with _patch.object(DR.paths, "PKG_DATA", _root):
        for _raw, _expected in (('{"v":1}', 1), ('{"v":2}', 2), ("{broken", 0), ('{"v":3}', 3)):
            _swap = _run / "replacement"
            _swap.write_text(_raw)
            os.utime(_swap, ns=(_stamp.st_atime_ns, _stamp.st_mtime_ns))
            _swap.replace(_table)
            check(
                f"同长度同 mtime 原子替换 {_raw} 即时选取正确版本",
                DR.paths.load_table("probe.json", root=_run) == {"v": _expected},
            )

        # 确定性模拟 Linux ext4/tmpfs 的 inode 复用 ABA（B -> 坏 A -> 复用 B，且同 mtime/ctime/size）。
        from types import SimpleNamespace as _NS

        _real_stat = os.stat
        _table_paths = {os.path.abspath(_table), os.path.realpath(_table)}
        _aba_ino = [101]

        def _fake_stat(path, *args, **kwargs):
            st = _real_stat(path, *args, **kwargs)
            if os.path.abspath(os.fspath(path)) in _table_paths:
                return _NS(
                    st_dev=st.st_dev,
                    st_ino=_aba_ino[0],
                    st_mtime_ns=_stamp.st_mtime_ns,
                    st_ctime_ns=_stamp.st_ctime_ns,
                    st_size=st.st_size,
                )
            return st

        with _patch.object(DR.paths.os, "stat", side_effect=_fake_stat):
            for _ino, _raw, _expected in (
                (101, '{"v":1}', 1),
                (102, '{"v":2}', 2),
                (101, "{broken", 0),
                (102, '{"v":3}', 3),
            ):
                _aba_ino[0] = _ino
                _table.write_text(_raw)
                check(
                    f"Linux inode 复用 ABA（ino={_ino}, {_raw}）不返回旧代缓存",
                    DR.paths.load_table("probe.json", root=_run) == {"v": _expected},
                )

    # 在读取旧字节之后、发布之前发生替换，当前这次查询也应重读。
    _table.write_text('{"v":4}')
    _original_read = Path.read_text

    def _replace_on_read(path, *args, **kwargs):
        raw = _original_read(path, *args, **kwargs)
        if path == _table.resolve() and raw == '{"v":4}':
            st = path.stat()
            _swap.write_text('{"v":5}')
            os.utime(_swap, ns=(st.st_atime_ns, st.st_mtime_ns))
            _swap.replace(path)
        return raw

    with _patch.object(Path, "read_text", _replace_on_read):
        check("热替换发生在读取与发布之间时重读同一版本", DR.paths.load_json(_table) == {"v": 5})

_orig_ws = DR.REGISTRY["weapons_stats.json"]["source"]
DR.REGISTRY["weapons_stats.json"]["source"] = None
try:
    _write(d3, "weapons_stats.json", {"weapon": {"name": "Weapon"}})
    r = _row(DR.evaluate(d3, NOW, tracked_files=["weapons_stats.json"]), "weapons_stats.json")
    check("反向：source=None ⇒ unknown", r is not None and r["status"] == "unknown", str(r))
finally:
    DR.REGISTRY["weapons_stats.json"]["source"] = _orig_ws
check(
    "反向：恢复后不再 unknown",
    _row(DR.evaluate(DATA, NOW), "weapons_stats.json")["status"] != "unknown",
)

_orig_rot = DR.REGISTRY["rotations.json"]["source"]
DR.REGISTRY["rotations.json"]["source"] = None
try:
    _rot["tenet"]["valence_snapshot"] = "2026-01-31T00:00:00+00:00"
    _write(d3, "rotations.json", _rot)
    r = _row(DR.evaluate(d3, NOW, tracked_files=["rotations.json"]), "rotations.json")
    check(
        "反向：轮次通过但来源未确认 ⇒ unknown（永不为 ok）",
        r is not None and r["status"] == "unknown",
        str(r),
    )
finally:
    DR.REGISTRY["rotations.json"]["source"] = _orig_rot

# ------------------------------------------------------------------ ⑦ resolve：面板看实际生效的那份
d4, d5 = _tmpdir(), _tmpdir()  # d5 充当运行目录
_tmp += [d4, d5]
_write(d4, "arb_ratings.json", {"_updated": "2026-01-01T00:00:00+00:00"})  # 种子：旧
_write(d5, "arb_ratings.json", {"_updated": NOW.isoformat()})  # 社区快照副本：新
_write(d4, "weapons_stats.json", {"weapon": {"name": "Weapon"}})
_res = lambda n: d5 / n  # noqa: E731 - weapons_stats 在 d5 不存在：seed_only 若误改看 d5 会报缺文件
_names = ["arb_ratings.json", "weapons_stats.json"]
r = _row(DR.evaluate(d4, NOW, tracked_files=_names), "arb_ratings.json")
check("resolve 缺省：读种子 ⇒ 仲裁评级过期", r is not None and r["status"] == "stale", str(r))
r = _row(DR.evaluate(d4, NOW, tracked_files=_names, resolve=_res), "arb_ratings.json")
check(
    "resolve=运行目录：community_snapshot 改看生效副本 ⇒ ok",
    r is not None and r["status"] == "ok",
    str(r),
)
r = _row(DR.evaluate(d4, NOW, tracked_files=_names, resolve=_res), "weapons_stats.json")
check("resolve 不影响 seed_only 文件", r is not None and r["status"] == "no_ttl", str(r))
check(
    "tracked_files=() ⇒ 不报未登记（面板不起 git 子进程）",
    not [x for x in DR.evaluate(d4, NOW, tracked_files=()) if x["status"] == "unregistered"],
)

with tempfile.TemporaryDirectory() as _dir:
    root = Path(_dir)
    data_dir = root / "core/data"
    data_dir.mkdir(parents=True)
    for name, valid in {
        "weapons_stats.json": {"weapon": {"name": "Weapon"}},
        "mods_stats.json": {"mods": {"mod": {"name": "Mod"}}, "names": {"mod": {"name": "Mod"}}},
        "damage_faction.json": {"table": {"Slash": {"Orokin": 1}}},
    }.items():
        with _patch.object(DR, "REGISTRY", {name: DR.REGISTRY[name]}):
            for label, raw, good in (
                ("截断", b'{"', False),
                ("数组", b"[]", False),
                ("仅元数据", b'{"_meta":{}}', False),
                ("空数据对象", b'{"table":{}, "mods":{}, "names":{}}', False),
                ("有效", json.dumps(valid).encode(), True),
            ):
                (data_dir / name).write_bytes(raw)
                rows = DR.evaluate(data_dir, tracked_files=[name], context="seed")
                row = rows[0]
                check(
                    f"登记表 {name} {label} 区分无 TTL 与文件完整性",
                    row["freshness_status"] == "no_ttl"
                    and row["integrity"] == ("ok" if good else "invalid")
                    and row["status"] == ("no_ttl" if good else "invalid")
                    and bool(DR.integrity_problems(rows)) != good,
                )
                if not IN_OSS:
                    from dist import package_release

                    with _patch.object(DR.paths, "PKG_DATA", data_dir):
                        try:
                            package_release.assert_registry_integrity()
                        except SystemExit as exc:
                            check(
                                f"打包拒绝 {name} {label} 并报文件名", not good and name in str(exc)
                            )
                        else:
                            check(f"打包通过 {name} {label}", good)
        (data_dir / name).unlink()

# 低精度文件系统中原位改写可得到完全相同的文件戳。两种方向都要判断当前内容。
with tempfile.TemporaryDirectory() as _root:
    _file = Path(_root) / "damage_faction.json"
    _meta = DR.REGISTRY[_file.name]
    _empty = '{"table":{}, "mods":{}, "names":{}}'
    _valid = '{"table": {"Slash": {"Orokin": 1}}}'
    assert len(_empty) == len(_valid)
    for _padding in (0, 16384):
        _file.write_text(_empty + " " * _padding)
        _fixed = _file.stat()
        with (
            _patch.object(Path, "stat", return_value=_fixed),
            _patch.object(
                DR, "time_ns", return_value=_fixed.st_ctime_ns + (0 if _padding else 2_000_000_000)
            ),
        ):
            for _idx, (_text, _good) in enumerate(
                ((_empty, False), (_valid, True), (_empty, False))
            ):
                _file.write_text(_text + " " * _padding)
                _fields = DR._fields(_file, _meta)
                check(
                    f"字段缓存同戳同长度覆盖 {_fixed.st_size} 字节第 {_idx + 1} 次",
                    ("error" not in _fields) == _good,
                )
            for _idx, _good in enumerate((True, False, True)):
                _file.write_text((_valid if _good else "!" * len(_valid)) + " " * _padding)
                _side = DR._run_side(_file, _meta, _file.name, "dict")
                check(
                    f"运行账本同戳覆盖 {_fixed.st_size} 字节第 {_idx + 1} 次",
                    _side["valid"] is _good,
                )

    # 未变更的大表仍应命中字段和账本缓存，不能为修复覆盖问题而每次全量解析。
    _file.write_text(_valid + " " * 16384)
    with _patch.object(DR, "time_ns", return_value=_file.stat().st_ctime_ns + 2_000_000_000):
        _cached = DR._fields(_file, _meta)
        _side = DR._run_side(_file, _meta, _file.name, "dict")
        with _patch.object(Path, "read_text", side_effect=AssertionError("稳定大表重复解析")):
            check(
                "稳定大表复用校验字段",
                DR._fields(_file, _meta) == _cached and "error" not in _cached,
            )
            check(
                "稳定大表复用运行账本",
                DR._run_side(_file, _meta, _file.name, "dict") == _side and _side["valid"],
            )

# 字段缓存：内容变了（size/mtime 变）必须重新取值；P4-AB 改以 wiki_snapshot 记录来源修订
_write(d4, "mods_stats.json", {"_meta": {"wiki_snapshot": "oldid 1"}})
r1 = _row(DR.evaluate(d4, NOW, tracked_files=()), "mods_stats.json")
_write(d4, "mods_stats.json", {"_meta": {"wiki_snapshot": "oldid 22"}})
r2 = _row(DR.evaluate(d4, NOW, tracked_files=()), "mods_stats.json")
check(
    "字段缓存随文件变化失效",
    r1["source_rev"] == "oldid 1" and r2["source_rev"] == "oldid 22",
    f"{r1['source_rev']} / {r2['source_rev']}",
)

# ------------------------------------------------------------------ ⑧ 有效数据账本（ledger，只读）
d6, d7 = _tmpdir(), _tmpdir()  # d6 = 随包种子目录，d7 = 运行目录
_tmp += [d6, d7]
index_name = "search_rows.tsv.gz"
with tempfile.TemporaryDirectory() as folder:
    run = Path(folder)
    (run / index_name).write_bytes(b"ignored")
    row = _row(DR.ledger(run, DATA), index_name)
    check("检索索引只采用通过源表校验的随包投影", row["active"] == "seed" and row["seed"]["valid"])
    broken = run / "package"
    broken.mkdir()
    (broken / index_name).write_bytes(b"broken")
    row = _row(DR.ledger(run, broken), index_name)
    check("损坏的检索投影在账本中可见", row["verdict"] == "seed_invalid")

_keys = [k for k in DR.REGISTRY if "*" not in k]
_disp_seed = {"snapshot": "2026-02-01T00:00:00+00:00", "disp": {f"k{i}": i for i in range(450)}}
_write(d6, "de/wiki_disp.json", _disp_seed)
_write(d6, "weapons_stats.json", {"a": {"name": "A"}})

rows = DR.ledger(d7, d6)
check(
    "ledger：行数 = REGISTRY 非通配键数（含 tracked=False 的运行期缓存）",
    len(rows) == len(_keys),
    f"{len(rows)} vs {len(_keys)}",
)
r = _row(rows, "de/wiki_disp.json")
check(
    "ledger：运行目录没有副本 ⇒ seed_in_use / active=seed",
    r is not None and r["verdict"] == "seed_in_use" and r["active"] == "seed",
    str(r),
)
check(
    "ledger：用随包种子不算问题",
    not any(x["file"] == "de/wiki_disp.json" for x in DR.ledger_problems(rows)),
)
r = _row(rows, "mods_stats.json")
check(
    "ledger：两边都没有 ⇒ none（随包种子缺失）",
    r is not None
    and r["verdict"] == "none"
    and r["active"] == "none"
    and r["seed"]["exists"] is False,
    str(r),
)
check(
    "ledger：缺随包种子进 ledger_problems",
    any(x["file"] == "mods_stats.json" for x in DR.ledger_problems(rows)),
)

# —— 运行副本坏 JSON ⇒ run_bad，插件已自动回落随包种子（P07，与 paths.read_path 同口径）——
_write(d7, "de/wiki_disp.json", {"snapshot": "x"})
(d7 / "de/wiki_disp.json").write_text("{坏", encoding="utf-8")
rows = DR.ledger(d7, d6)
r = _row(rows, "de/wiki_disp.json")
check(
    "ledger：运行副本坏 JSON ⇒ run_bad / active=seed（已回落种子）",
    r is not None
    and r["verdict"] == "run_bad"
    and r["active"] == "seed"
    and "已自动回落随包种子" in r["advice"],
    str(r),
)
check(
    "S4：坏 JSON 与回落动作分开，解析错误单独保留",
    r is not None
    and r["reason_code"] == "run_json_fallback"
    and r["action_code"] == "check_runtime_copy"
    and r["params"]["file"] == r["file"]
    and r["observed_at"] == r["seed"]["observed"]
    and r["detail_code"] == r["run"]["reason_code"] == "invalid_json"
    and "Expecting" in r["run"]["diagnostic"],
)


# —— P07：paths.read_path 坏 JSON 副本回落种子（双向）——
from core import paths as _P07  # noqa: E402

_d07 = _tmpdir()
_tmp.append(_d07)
_prev07 = _P07._RUN
_P07.set_run_dir(_d07)
try:
    (_d07 / "arb_ratings.json").write_text("{坏", encoding="utf-8")
    check(
        "P07：运行副本坏 JSON + 有种子 ⇒ read_path 回落种子",
        _P07.read_path("arb_ratings.json") == _P07.PKG_DATA / "arb_ratings.json",
    )
    (_d07 / "arb_ratings.json").write_text('{"ok": 1}', encoding="utf-8")
    check(
        "P07：副本修好（内容变了）⇒ 重新判定，读回运行副本",
        _P07.read_path("arb_ratings.json") == _d07 / "arb_ratings.json",
    )
    (_d07 / "zz_no_seed.json").write_text("{坏", encoding="utf-8")
    check(
        "P07：没有包内种子的文件（用户存档等）坏了也不改路径",
        _P07.read_path("zz_no_seed.json") == _d07 / "zz_no_seed.json",
    )
finally:
    _P07.set_run_dir(_prev07)
check(
    "ledger：run_bad 进 ledger_problems 且记了原因",
    any(x["file"] == "de/wiki_disp.json" for x in DR.ledger_problems(rows))
    and r is not None
    and "JSON 解析失败" in r["run"]["why"],
    str(r),
)

# —— 可解析但空的运行副本继续生效，保留细因和操作建议 ——
_write(d7, "de/wiki_disp.json", {})
r = _row(DR.ledger(d7, d6), "de/wiki_disp.json")
check(
    "ledger：空对象副本仍生效，细因为内容为空",
    r["verdict"] == r["reason_code"] == "run_bad"
    and r["active"] == "run"
    and r["detail_code"] == r["run"]["reason_code"] == "empty_content"
    and r["run"]["diagnostic"] is None
    and r["action_code"] == "check_runtime_copy"
    and "内容为空" in r["advice"],
    str(r),
)

# —— 社区静态快照校验（复用 community_static_ok）——
_write(d7, "arb_ratings.json", {"_updated": NOW.isoformat(), "nodes": {"a": {"n": 1}}})
r = _row(DR.ledger(d7, d6), "arb_ratings.json")
check(
    "ledger：社区快照校验生效（节点 < 50）⇒ run_bad",
    r is not None
    and r["verdict"] == "run_bad"
    and r["detail_code"] == "snapshot_nodes_short"
    and "节点太少" in r["run"]["why"],
    str(r),
)
(d7 / "arb_ratings.json").unlink()

# —— 新旧对照：比种子旧 ⇒ run_older；比种子新 ⇒ run_ok ——
_disp_run = {"snapshot": "2026-01-01T00:00:00+00:00", "disp": {f"k{i}": i for i in range(450)}}
_write(d7, "de/wiki_disp.json", _disp_run)
r = _row(DR.ledger(d7, d6), "de/wiki_disp.json")
check(
    "ledger：运行副本比随包种子旧 ⇒ run_older",
    r is not None and r["verdict"] == "run_older" and "比随包种子" in r["advice"],
    str(r),
)
check(
    "S4：旧副本给出两份观测值和恢复动作",
    r is not None
    and r["reason_code"] == "run_older"
    and r["action_code"] == "refresh_or_remove"
    and r["params"]["run_time"] == r["observed_at"] == r["run"]["observed"]
    and r["params"]["seed_time"] == r["seed"]["observed"],
)

_disp_run["snapshot"] = "2026-03-01T00:00:00+00:00"
_write(d7, "de/wiki_disp.json", _disp_run)
rows = DR.ledger(d7, d6)
r = _row(rows, "de/wiki_disp.json")
check(
    "ledger：运行副本比种子新 ⇒ run_ok / active=run",
    r is not None and r["verdict"] == "run_ok" and r["active"] == "run",
    str(r),
)
check(
    "ledger：run_ok 不算问题",
    not any(x["file"] == "de/wiki_disp.json" for x in DR.ledger_problems(rows)),
)

# —— 副本与种子「不是同一种东西」⇒ run_bad；seed_only 有副本 ⇒ run_unexpected ——
_write(d7, "weapons_stats.json", [1])
r = _row(DR.ledger(d7, d6), "weapons_stats.json")
check(
    "ledger：副本顶层类型与种子不同 ⇒ run_bad",
    r is not None
    and r["verdict"] == "run_bad"
    and r["detail_code"] == "root_type_mismatch"
    and r["detail_params"] == {"actual": "list", "expected": "dict"}
    and "类型" in r["run"]["why"],
    str(r),
)
_write(d7, "weapons_stats.json", {"a": 2})
r = _row(DR.ledger(d7, d6), "weapons_stats.json")
check(
    "ledger：seed_only 却有运行副本 ⇒ run_unexpected",
    r is not None and r["verdict"] == "run_unexpected",
    str(r),
)

# —— 运行期缓存（override=runtime_only / tracked=False）——
_write(d7, "wm_ranks.json", {"x": 1})
rows = DR.ledger(d7, d6)
r = _row(rows, "wm_ranks.json")
check(
    "ledger：运行期缓存有副本 ⇒ run_only",
    r is not None and r["verdict"] == "run_only" and r["active"] == "run",
    str(r),
)
check(
    "ledger：run_only 不算问题",
    not any(x["file"] == "wm_ranks.json" for x in DR.ledger_problems(rows)),
)
r = _row(rows, "riven_weekly.json")
check(
    "ledger：运行期缓存还没生成 ⇒ not_yet / active=none",
    r is not None and r["verdict"] == "not_yet" and r["active"] == "none",
    str(r),
)
check(
    "ledger：not_yet 不算问题",
    not any(x["file"] == "riven_weekly.json" for x in DR.ledger_problems(rows)),
)

# 资产清单独立于通用运行覆盖层，状态与账本均只读。
with tempfile.TemporaryDirectory() as _dir:
    asset_root = Path(_dir)
    asset_pkg, asset_run = asset_root / "package", asset_root / "runtime"
    asset_pkg.mkdir()
    asset_run.mkdir()
    manager = AP.AssetPackManager(asset_run, package_data=asset_pkg)
    _write(asset_run, AP.MANIFEST, {"schema": 1, "packs": [{"untrusted": True}]})
    before_run = _tree_md5(asset_run)
    row = _row(DR.ledger(asset_run, asset_pkg), AP.MANIFEST)
    check(
        "资产清单缺种子时拒绝生效，运行副本已忽略",
        row["active"] == "none"
        and row["run"]["exists"]
        and "已忽略" in row["advice"]
        and DR.asset_pack_status(manager)["manifest_status"] == "manifest_unavailable",
    )
    _write(asset_pkg, AP.MANIFEST, {"schema": 1, "packs": [{"pack_id": "incomplete"}]})
    rows = DR.evaluate(asset_pkg, context="seed", tracked_files=(), resolve=lambda n: asset_run / n)
    row = _row(rows, AP.MANIFEST)
    check(
        "语法正确的非法描述符被种子完整性检查阻断",
        row["integrity"] == "invalid"
        and any(AP.MANIFEST in issue for issue in DR.integrity_problems(rows)),
    )
    rows = DR.ledger(asset_run, asset_pkg)
    row = _row(rows, AP.MANIFEST)
    check(
        "非法资产清单在面板账本中显示随包种子无效且不生效",
        row["seed"]["valid"] is False
        and row["active"] == "none"
        and row["verdict"] == "seed_invalid"
        and row["seed"]["why"] in row["advice"]
        and row in DR.ledger_problems(rows),
        str(row),
    )
    _write(asset_pkg, AP.MANIFEST, {"schema": 1, "packs": []})
    row = _row(DR.ledger(asset_run, asset_pkg), AP.MANIFEST)
    check(
        "合法空生产清单生效，并标记运行副本已忽略",
        row["active"] == "seed"
        and row["seed"]["valid"]
        and row["run"]["valid"] is None
        and "已忽略" in row["advice"],
    )
    check(
        "独立资产状态只读取随包清单且无写入",
        DR.asset_pack_status(manager)
        == {"asset_auto_download": True, "manifest_status": "ok", "packs": []}
        and before_run == _tree_md5(asset_run)
        and not (asset_run / "assets").exists(),
    )

# —— 用户存档保护：不在 REGISTRY 的文件一个都不许出现在账本里 ——
_write(d7, "subs.json", {"subs": []})
check(
    "ledger：不在 REGISTRY 的用户存档不出现在账本里",
    not any(r["file"] == "subs.json" for r in DR.ledger(d7, d6)),
)
check("ledger：run_dir == pkg_dir ⇒ []（没有覆盖层可言）", DR.ledger(d6, d6) == [])

# —— 只读：调用前后运行目录的文件清单与内容 md5 必须一模一样 ——
_before = _tree_md5(d7)
DR.ledger(d7, d6)
check("ledger 只读：运行目录清单与内容 md5 前后一致", _tree_md5(d7) == _before)

# CLI 对运行目录执行只读检查。
_p = subprocess.run(
    [sys.executable, "-m", "core.data_registry", "--ledger", str(d7)],
    cwd=ROOT,
    capture_output=True,
    text=True,
)
_out = _p.stdout.strip().splitlines()
_clrows = DR.ledger(d7, DATA)  # CLI 的 pkg 缺省 = 真实包内种子（paths.PKG_DATA）
check(
    "CLI：有问题 ⇒ rc=1 且末行以 LEDGER| 开头",
    _p.returncode == 1 and bool(_out) and _out[-1].startswith("LEDGER|"),
    f"rc={_p.returncode} {_p.stdout[-160:]!r}",
)
check(
    "CLI：每个文件一行 + 末行汇总",
    len(_out) == len(_clrows) + 1,
    f"{len(_out)} vs {len(_clrows) + 1}",
)
check(
    "CLI：汇总数字与账本一致",
    _out[-1] == f"LEDGER|rows={len(_clrows)}|problems={len(DR.ledger_problems(_clrows))}",
    _out[-1] if _out else "",
)

# ------------------------------------------------------------------ ⑨ oss=False：开源 / 市场包不随附
check(
    "wiki_disp.json 标 oss=False（与 package_release.OSS_EXCLUDE_FILES 一致）",
    DR.REGISTRY["de/wiki_disp.json"].get("oss") is False,
)
d9 = _tmpdir()
_tmp.append(d9)
r = _row(DR.evaluate(d9, NOW, tracked_files=()), "de/wiki_disp.json")
check(
    "oss=False 缺文件 ⇒ not_bundled（不是 missing，不进完整性问题）",
    r is not None and r["status"] == "not_bundled" and not [x for x in DR.integrity_problems([r])],
    str(r),
)
r = _row(DR.evaluate(d9, NOW, tracked_files=()), "weapons_stats.json")
check("对照：oss=True 缺文件仍 ⇒ missing", r is not None and r["status"] == "missing", str(r))
_d9run = _tmpdir()
_tmp.append(_d9run)
_lr = [x for x in DR.ledger(_d9run, d9) if x["file"] == "de/wiki_disp.json"]
check(
    "账本：oss=False 两边都没有 ⇒ not_yet，不进 ledger_problems",
    _lr and _lr[0]["verdict"] == "not_yet" and not DR.ledger_problems(_lr),
    str(_lr),
)

# 包内骨架与运行期缺值分开；真实面板入口传 resolve=paths.read_path。
_seed = {
    "tenet": {
        "mode": "refresh_only",
        "epoch": "2026-09-12T00:00:00+00:00",
        "period_hours": 96,
        "items": [{"en": f"Tenet {i}", "cn": f"信条{i}"} for i in range(5)],
    },
    "coda": {
        "mode": "batch_cycle",
        "epoch": "2026-09-13T00:00:00+00:00",
        "period_hours": 96,
        "anchor_idx": 0,
        "batch_label": ["A", "B"],
        "batches": [
            [{"en": f"Coda {i}-{j}", "cn": f"终幕{i}-{j}"} for j in range(7)] for i in range(2)
        ],
    },
}
_dseed = _tmpdir()
_tmp.append(_dseed)
_write(_dseed, "rotations.json", _seed)
_rseed = _row(DR.evaluate(_dseed, NOW, tracked_files=[], context="seed"), "rotations.json")
check("无值种子显式seed合法", _rseed["status"] == "ok", str(_rseed))
_rrun = _row(DR.evaluate(_dseed, NOW, tracked_files=[], context="runtime"), "rotations.json")
check("无值运行期仍报警", _rrun["status"] == "stale", str(_rrun))
_rrun = _row(
    DR.evaluate(_dseed, NOW, tracked_files=[], resolve=lambda k: _dseed / k), "rotations.json"
)
check("面板resolve回落无值种子仍报警", _rrun["status"] == "stale", str(_rrun))
with (
    _patch.object(DR.paths, "PKG_DATA", _dseed),
    _patch.object(DR.paths, "run_dir", return_value=_dseed / "runtime"),
):
    _auto = _row(DR.evaluate(_dseed, NOW, tracked_files=[]), "rotations.json")
check("运行目录启用时auto回落包内种子仍报警", _auto["status"] == "stale", str(_auto))
for _field in (
    "bonus",
    "element",
    "valence_snapshot",
    "valence_source",
    "valence_values_since",
    "batch_values_since",
):
    _bad = json.loads(json.dumps(_seed))
    _bad["tenet"][_field] = None
    check(f"种子残留{_field}拒绝", bool(DR.valence_seed_problems(_bad)))
_bad = json.loads(json.dumps(_seed))
_bad["coda"]["batches"][1].pop()
check("种子名称骨架缺项拒绝", bool(DR.valence_seed_problems(_bad)))
check("种子坏JSON对象拒绝", bool(DR.valence_seed_problems(None)))

# 言录使静态种子与运行期真实货单双向隔离。
_acr_seed = json.loads((DATA / "de/acrichis_week.json").read_text(encoding="utf-8"))
check("言录使真实包内静态目录合法", not DR.acrithis_seed_problems(_acr_seed))
_write(_dseed, "de/acrichis_week.json", _acr_seed)
for _context, _want in (("seed", "ok"), ("runtime", "stale"), ("auto", "stale")):
    _r = _row(DR.evaluate(_dseed, NOW, tracked_files=[], context=_context), "de/acrichis_week.json")
    check(f"言录使静态目录context={_context}", _r["status"] == _want, str(_r))
for _field in ("items", "expiry", "observed", "source"):
    _bad = {**_acr_seed, _field: None}
    check(f"言录使种子动态字段{_field}即使空仍拒绝", bool(DR.acrithis_seed_problems(_bad)))
for _case in ("catalog", "price", "name", "rule", "notes"):
    _bad = json.loads(json.dumps(_acr_seed))
    _first = next(iter(_bad["_en_catalog"]))
    if _case == "catalog":
        del _bad["_en_catalog"][_first]
    elif _case == "price":
        _bad["_en_catalog"][_first]["price"] = True
    elif _case == "name":
        _bad["_en_catalog"][_first]["name"] = ""
    elif _case == "rule":
        _bad["_reset_rule"] = "每天"
    else:
        _bad["_zh_official_notes"] = {}
    check(f"言录使静态{_case}损坏拒绝", bool(DR.acrithis_seed_problems(_bad)))
for _items in ([], [{"name": "商品"}], [{"name": "商品", "price": 0}]):
    _write(
        _dseed, "de/acrichis_week.json", {"expiry": "2099-01-01T00:00:00+00:00", "items": _items}
    )
    _r = _row(
        DR.evaluate(_dseed, NOW, tracked_files=[], context="runtime"), "de/acrichis_week.json"
    )
    check(f"言录使未来expiry不掩盖残缺货单{_items}", _r["status"] == "stale", str(_r))

from core.api_client import community_acrithis_ok as _acr_ok  # noqa: E402

_acr_runtime = {"expiry": "2099-01-01T00:00:00+00:00", "items": [{"name": "商品", "price": 10}]}
for _case in ("qty", "timezone", "old_observed"):
    _bad = json.loads(json.dumps(_acr_runtime))
    if _case == "qty":
        _bad["items"][0]["qty"] = -1
    elif _case == "timezone":
        _bad["expiry"] = "2099-01-01T00:00:00"
    else:
        _bad["observed"] = "January 1, 2026"
    _write(_dseed, "de/acrichis_week.json", _bad)
    _r = _row(
        DR.evaluate(_dseed, NOW, tracked_files=[], context="runtime"), "de/acrichis_week.json"
    )
    _ok, _why = _acr_ok(_bad, NOW)
    check(
        f"言录使registry与api同源拒绝{_case}",
        not _ok and _r["status"] == "stale" and _r["detail"] == _why,
        str(_r),
    )

# 工具真实CLI main，所有抓取与修订读取用桩；预览零写与显式运行缓存写双向。
import importlib.util as _ilu  # noqa: E402

_spec = _ilu.spec_from_file_location("_fetch_valence_test", ROOT / "scripts/fetch_valence.py")
_fv = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(_fv)
_source = _dseed / "source.json"
_source.write_text(json.dumps(_seed), encoding="utf-8")
_raw = _dseed / "raw.txt"
_raw.write_text("offline fixture", encoding="utf-8")
_parsed = {
    "coda": {},
    "tenet": [dict(row, element="Heat", bonus=40) for row in _seed["tenet"]["items"]],
}
_args = [
    "fetch_valence.py",
    "--wikitext",
    str(_raw),
    str(_raw),
    "--since",
    "2026-09-20T00:00:00+00:00",
    "-",
]
_before = _source.read_bytes()
with (
    _patch.object(_fv, "ROTATION_FILE", _source),
    _patch.object(_fv, "parse_wikitext", return_value=_parsed),
    _patch.object(sys, "argv", _args),
):
    _fv.main()
check(
    "fetch默认预览零写", _source.read_bytes() == _before and not (_dseed / "runtime.json").exists()
)
_preview_target = _dseed / "预览目录" / "rotations.json"
with (
    _patch.object(_fv, "ROTATION_FILE", _source),
    _patch.object(_fv, "parse_wikitext", return_value=_parsed),
    _patch.object(sys, "argv", _args + ["--output", str(_preview_target), "--dry-run"]),
):
    _fv.main()
check("fetch显式dry-run不创建输出目录", not _preview_target.parent.exists())
_target = _dseed / "新目录" / "runtime.json"
with (
    _patch.object(_fv, "ROTATION_FILE", _source),
    _patch.object(_fv, "parse_wikitext", return_value=_parsed),
    _patch.object(sys, "argv", _args + ["--output", str(_target)]),
):
    _fv.main()
check(
    "fetch显式运行期新目录缓存可写",
    json.loads(_target.read_text())["tenet"]["items"][0]["bonus"] == 40
    and _source.read_bytes() == _before,
)
# 逐组接受完整新表。包括旧表含全量数值、来表缺行/重复/非法字段的情形。
for _section, _batch in (("tenet", 0), ("coda", 1), ("coda", 2)):
    _old = json.loads(_source.read_bytes())
    # 固定为 epoch 后一周期，anchor=1，因此当前为 A 批。
    _clock = datetime(2026, 9, 17, tzinfo=timezone.utc)
    _old["coda"]["anchor_idx"] = 1
    _section_data = _old[_section]
    _items = _section_data["batches"][_batch - 1] if _batch else _section_data["items"]
    for _it in _items:
        _it.update(element="Heat", bonus=30)
    _section_data["valence_snapshot"] = "old"
    if _batch:
        _section_data["batch_values_since"] = ["old", "old"]
    else:
        _section_data["valence_values_since"] = "old"
    _new = [dict(row, element="Cold", bonus=50) for row in _items]
    for _label, _incoming in (
        ("缺一项", _new[:-1]),
        ("重复一项", _new + _new[:1]),
        ("元素无效", [dict(_new[0], element="bad"), *_new[1:]]),
        ("加成越界", [dict(_new[0], bonus=61), *_new[1:]]),
        ("完整新表", _new),
    ):
        _data = json.loads(json.dumps(_old))
        _input = {
            "tenet": [] if _batch else _incoming,
            "coda": {_batch: _incoming} if _batch else {},
        }
        with (
            _patch.object(_fv, "ROTATION_FILE", _source),
            _patch.object(_fv, "datetime", wraps=datetime) as _dt,
        ):
            _dt.now.return_value = _clock
            _fv.apply(_data, _input, revs={_section: "2026-11-25T00:00:00+00:00"})
        if _label == "完整新表":
            _group = _data[_section]
            _since = (
                _group["batch_values_since"][_batch - 1]
                if _batch
                else _group["valence_values_since"]
            )
            _actual = _group["batches"][_batch - 1] if _batch else _group["items"]
            check(
                f"{_section}{_batch} 同时发布整组和修订时间",
                _actual == _new
                and _since == "2026-11-25T00:00:00+00:00"
                and (
                    not _batch
                    or (
                        _group["batch_values_since"][2 - _batch] == "old"
                        and _group["valence_snapshot"]
                        == (_clock.isoformat() if _batch == 1 else "old")
                    )
                ),
            )
        else:
            check(f"{_section}{_batch} {_label} 保留整组数值和旧时间", _data == _old)

with _patch.object(_fv, "ROTATION_FILE", _source):
    _damaged = json.loads(_source.read_bytes())
    _damaged["tenet"]["items"] = [None]
    try:
        _fv.apply(_damaged, _parsed)
    except SystemExit:
        check("旧缓存含 null，数值改变仍要求修订时间", _damaged["tenet"]["items"] == [None])
    else:
        check("坏行重建前缺修订应拒绝", False)
    _fv.apply(_damaged, _parsed, revs={"tenet": _clock.isoformat()})
    check(
        "旧缓存含 null，按完整有效的五项重建",
        _damaged["tenet"]["items"] == _parsed["tenet"]
        and _damaged["tenet"]["valence_values_since"] == _clock.isoformat(),
    )

for _target_bad in (_source, _dseed / "core/data/rotations.json"):
    with (
        _patch.object(_fv, "ROTATION_FILE", _source),
        _patch.object(sys, "argv", _args + ["--output", str(_target_bad)]),
    ):
        try:
            _fv.main()
        except SystemExit as _exc:
            check("fetch拒绝源码种子写回", _exc.code == 2)
        else:
            check("fetch拒绝源码种子写回", False)

with _patch.object(_fv, "ROTATION_FILE", _source):
    for _cache in ({}, {"tenet": [], "coda": None}):
        _fv.apply(_cache, _parsed, revs={"tenet": _clock.isoformat()})
        assert _cache["tenet"]["epoch"] == json.loads(_source.read_bytes())["tenet"]["epoch"]
        assert _cache["tenet"]["items"] == _parsed["tenet"]
    for _stamp in ("bad", "2026-11-25"):
        _cache = {}
        try:
            _fv.apply(_cache, _parsed, revs={"tenet": _stamp})
        except SystemExit:
            assert not _cache
        else:
            raise AssertionError("无有效修订时刻不能发布效价")

for _p in _tmp:
    shutil.rmtree(_p, ignore_errors=True)

print()
if fails:
    print(f"✗ {fails} 项失败")
    sys.exit(1)
print("✓ 全部通过")
