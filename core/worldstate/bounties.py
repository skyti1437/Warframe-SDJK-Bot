"""集团赏金、阶段和社区补充。"""

from __future__ import annotations

import json
import re
from copy import deepcopy

from .. import i18n, paths
from ..game_terms import language_term, term
from ..ui_messages import ui

from .language import _prettify, language_text_zh
from .nightwave import _event_identity, _script_parameters
from .tables import _load, _load_file
from .times import _iso_of, _oid


def _syndicate_display(tag: str) -> str:
    table = {
        "CetusSyndicate": "Ostrons",
        "SolarisSyndicate": "Solaris United",
        "EntratiSyndicate": "Entrati",
        "EntratiLabSyndicate": "EntratiLab",
        "HexSyndicate": "HexCity",
        "HoldfastSyndicate": "Holdfasts",
        "TauFornaxSyndicate": "TauFornax",
    }
    return table.get(tag, "")


_TIER_RE = re.compile(r"Tier([A-F])", re.I)


def _load_job_names() -> dict:
    # DATA_DIR 指向 core/data/de，任务名表在上层 core/data/ 下。
    # 早期写成 DATA_DIR.parent / "data" 会多拼一层 data（core/data/data/...），
    # 导致文件不存在、表恒为空，所有赏金阶段只剩等级没有任务名。
    p = paths.PKG_DATA / "bounty_job_names.json"
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            pass
    return {}


def _load_job_meta() -> dict:
    """DE 官方导出重建的赏金表（``core/data/de/bounty_jobs_zh.json``）。

    键是 jobType 资产路径（小写），值是 ``{name, desc, stages, final}``：

      * ``name``  官方赏金名（旧表 ``bounty_job_names.json`` 里
        「Dirt Unit / Dog Boards / Served Cold」这类英文条目在这里都有中文名）
      * ``desc``  目标描述
      * ``final`` 末阶段遭遇战代码列表 —— 赏金的任务类型取它（DE 的 job
        只有资产路径、没有节点，拿不到节点级任务类型）
      * ``stages`` 阶段数
    """
    return _load("bounty_jobs_zh.json")


_JOB_NAMES = _load_job_names()


def _job_meta() -> dict:
    """按当前显示语言取赏金元数据表（英文模式读 bounty_jobs_en.json）。"""
    return _load_job_meta() or {}


def _job_names() -> dict:
    """旧的英→中赏金名兜底表；英文模式不用（DE 原名本身就是英文）。"""
    return {} if i18n.is_en() else _JOB_NAMES


# ---------------------------------------------------------------------------
# 金星「深矿」钢铁之路档 —— **社区观测**登记（2026-09-26）
# ---------------------------------------------------------------------------
# 用户实测：金星共 8 档，而 DE worldState 的 SolarisSyndicate.Jobs **只下发 7 档**，
# 缺「深矿：企业重组（钢铁之路）130-140」。三方排查（都是实测）：
#   · DE worldState  ✗ 只有 7 个 job
#   · oracle `VenusJobManifest.json` ✗ 无 130 档
#   · DE 公开导出 `ExportBounties.json` / `ExportSyndicates.json` ✗ 无 Deepmine/Enterprise/130
#     （`ExportSyndicates` 里的 Nokko 命中是「夜帽追思」阵营，不是深矿 job）
# 补充档位的奖励取自 DE 钢铁版表 NokkoColonyRewardsSteel{,B,C}，
# 对应 bounty_pools.json 的「深矿·企业重组·钢铁」。普通版的奖励数量不同。
# 中文名取自**官方简中表**（`/Lotus/Language/NokkoColony/LocationName`=深矿、`Job2Name`=企业重组）。
# ⚠️ 来源=社区观测，**不是 DE 下发的数据**：`source` 字段随卡面注明，便于区分与复核。
# 任务名随轮换变化，三张奖励表与任务的对应关系如下。
#   A = 解放小动物（FungusHeart 心肌菌孢子 + 机体/枪机）
#   B = 企业重组  （CoolantItem 热能软泥 + 系统/枪管）← 旧池取自这张
#   C = 花园除草  （VenusCoconut 葛嘉里菌孢子 + 头部神经光元/枪托）
# DE 不下发「当前是哪一档」⇒ 卡面**不写死任务名**（改「深矿（钢铁之路）」），
# 并在注脚说明轮换；奖励仍列钢铁版三表合并（覆盖所有可能轮换）。
def _solaris_supplement_job(entry: dict) -> dict:
    """社区观测补档：英文与繁中模式换成官方地名与钢铁之路名称（NokkoColony/LocationName）。"""
    job = dict(
        entry,
        **{key: value for key, value in _event_identity("community").items() if key not in entry},
    )
    if i18n.uses_tc_pack():
        place = language_term("/Lotus/Language/NokkoColony/LocationName").text
        hard = language_term("/Lotus/Language/Labels/HardMode").text
        name = ui("bounty.solaris_sp_name", place=place, hard=hard)
        job["jobType"] = name
        job["_jobName"] = name
        return job
    if i18n.is_en():
        place = language_text_zh("/Lotus/Language/NokkoColony/LocationName") or "Deepmines"
        job["jobType"] = f"{place} (Steel Path)"
        job["_jobName"] = f"{place} (Steel Path)"
    return job


SOLARIS_SUPPLEMENT_JOBS: tuple[dict, ...] = (
    {
        "jobType": "深矿 企业重组（钢铁之路）",
        "jobTypeKey": "NokkoColonyEnterpriseSP",
        "isNarmer": False,
        "enemyLevels": [130, 140],
        "standingStages": [],
        "masteryReq": None,
        "rewardTable": "NokkoColonyRewardsSteel",
        "_jobName": "深矿（钢铁之路）",
        "_jobDesc": "",
        "_jobFinal": [],
        "_jobStages": 0,
        "source": "community",
    },
)


def adapt_community_syndicate_missions(rows: list[dict]) -> list[dict]:
    """把社区赏金字段转换为卡面契约；只凭精确任务标识关联官方元数据。

    社区 id 是资产末段加时间戳。普通/合一众可能同名，必须同时核对
    地区和奖励表分支；未知任务保留社区名称，不猜任务类型或奖励轮次。
    """
    regions = {
        "CetusSyndicate": "/eidolon/jobs/",
        "SolarisSyndicate": "/venus/jobs/",
        "EntratiSyndicate": "/infestedmicroplanet/jobs/",
    }
    syndicate_keys = {
        "Ostrons": "CetusSyndicate",
        "Solaris United": "SolarisSyndicate",
        "Entrati": "EntratiSyndicate",
        "The Holdfasts": "ZarimanSyndicate",
        "Cavia": "EntratiLabSyndicate",
        "The Hex": "HexSyndicate",
        "Fornax Alliance": "TauFornaxSyndicate",
    }
    result = deepcopy(rows)
    for syndicate in result:
        raw_key = syndicate.get("syndicateKey") or ""
        key = (
            syndicate_keys.get(raw_key) or syndicate_keys.get(syndicate.get("syndicate")) or raw_key
        )
        syndicate["syndicateKey"] = key
        region = regions.get(key)
        jobs = syndicate.get("jobs") or []
        for job in jobs:
            if any(
                job.get("jobTypeKey") == entry["jobTypeKey"] for entry in SOLARIS_SUPPLEMENT_JOBS
            ):
                job.update(_solaris_supplement_job(job))
                continue
            table = job.get("uniqueName") or job.get("rewardTable") or ""
            job["rewardTable"] = table
            identity = str(job.get("id") or "").lower()
            explicit = job.get("jobTypePath") or job.get("jobType") or ""
            path = explicit if isinstance(explicit, str) and explicit.startswith("/") else ""
            meta_by_path = _job_meta()
            if not path and region:
                table_name = table.rsplit("/", 1)[-1]
                narmer = None
                if "narmer" in table.casefold():
                    narmer = True
                elif re.fullmatch(r"(?:[a-z]+)?tier[a-z]table[a-c]rewards", table_name, re.I):
                    narmer = False
                matches = []
                for candidate in meta_by_path:
                    tail = candidate.rsplit("/", 1)[-1]
                    suffix = identity[len(tail) :] if identity.startswith(tail) else ""
                    branch_matches = narmer is None or ("/narmer/" in candidate) == narmer
                    if region in candidate and branch_matches and suffix.isdecimal():
                        matches.append(candidate)
                if len(matches) == 1:
                    path = matches[0]
            meta = {}
            if path:
                job["jobTypePath"] = path
                job["jobTypeKey"] = path.rsplit("/", 1)[-1]
                job["isNarmer"] = "/narmer/" in path.casefold()
                meta = _localized_job(path, meta_by_path.get(path.casefold()) or {})
            job["_jobName"] = meta.get("name") or job.get("_jobName") or job.get("type") or ""
            if key == "EntratiSyndicate" and re.search(r"VaultBountyTier[ABC]", table, re.I):
                job["_jobName"] = ""
            job["_jobDesc"] = meta.get("desc") or job.get("_jobDesc") or ""
            job.update(
                _event_identity(
                    "community",
                    path,
                    job.get("language_key") or (f"bounty:{path}" if path else ""),
                    _script_parameters(job),
                )
            )
            job["title_source"] = "client" if meta.get("name") else "community"
            job["desc_source"] = (
                "client" if meta.get("desc") else "community" if job["_jobDesc"] else ""
            )
            # final 来自已匹配官方任务的遭遇战代码，不能从英文名称猜类型。
            job["_jobFinal"] = list(meta.get("final") or job.get("_jobFinal") or [])
        if key == "SolarisSyndicate":
            jobs.extend(
                _solaris_supplement_job(entry)
                for entry in SOLARIS_SUPPLEMENT_JOBS
                if not any(
                    job.get("jobTypeKey") == entry["jobTypeKey"]
                    or re.fullmatch(
                        re.escape(entry["jobTypeKey"]) + r"\d*",
                        str(job.get("id") or ""),
                        re.I,
                    )
                    or re.fullmatch(
                        re.escape(entry["rewardTable"]) + r"[ABC]?",
                        job["rewardTable"].rsplit("/", 1)[-1],
                        re.I,
                    )
                    for job in jobs
                )
            )
            syndicate["jobs"] = jobs
    return result


def _localized_job(path: str, row: dict) -> dict:
    if not path or not i18n.locale_view():
        return row
    english = (_load_file("bounty_jobs_en.json") or {}).get(path.casefold()) or {}
    localized = dict(row)
    for field in ("name", "desc"):
        result = term(f"bounty:{path}", field, official_en=english.get(field) or "")
        if result.resolved_locale:
            localized[field] = result.text
    return localized


def _parse_syndicate_missions(raw: dict) -> list[dict]:
    out = []

    for s in raw.get("SyndicateMissions") or []:
        display = _syndicate_display(s.get("Tag", ""))
        if not display:
            continue
        jobs = []
        for j in s.get("Jobs") or []:
            raw_jt = j.get("jobType", "") or ""
            jt_tail = raw_jt.rsplit("/", 1)[-1]
            # rewards 指向奖励池表（VenusTierETableARewards / NarmerTableARewards ...），
            # 它才是“这一档该用哪个池”的权威依据：Entrati 的 job 顺序与 Tier 并不一致，
            # 100-100 档的 Tier 也与 40-60 档相同，靠位置索引推断必然错位。
            reward_table = (j.get("rewards", "") or "").rsplit("/", 1)[-1]
            _meta = _localized_job(raw_jt, _job_meta().get(raw_jt.lower()) or {})
            jobs.append(
                {
                    **_event_identity(
                        "de", raw_jt, f"bounty:{raw_jt}" if raw_jt else "", _script_parameters(j)
                    ),
                    "title_source": "client" if _meta.get("name") else "asset",
                    "desc_source": "client" if _meta.get("desc") else "",
                    "jobType": _prettify(raw_jt),
                    "jobTypeKey": jt_tail,
                    "jobTypePath": raw_jt,
                    "isNarmer": "/narmer/" in raw_jt.casefold(),
                    "enemyLevels": [j.get("minEnemyLevel"), j.get("maxEnemyLevel")],
                    "standingStages": j.get("xpAmounts") or [],
                    "masteryReq": j.get("masteryReq"),
                    "rewardTable": reward_table,
                    # 任务名表以完整资产路径（小写）为键：Eidolon 的合一众分支与普通
                    # 分支末段同名（都叫 AttritionBountyExt），只按末段查会把两档混为
                    # 一谈。末段回退仅用于兼容旧的短键条目。
                    # 优先用 DE 官方导出重建的 bounty_jobs_zh.json（含中文名 + 描述 +
                    # 末阶段类型），旧表 bounty_job_names.json 只作兜底。
                    "_jobName": (
                        _meta.get("name")
                        or _job_names().get(raw_jt.lower())
                        or _job_names().get(jt_tail, "")
                    ),
                    "_jobDesc": _meta.get("desc") or "",
                    "_jobFinal": _meta.get("final") or [],
                    "_jobStages": _meta.get("stages") or 0,
                }
            )
        # ★ 金星：补上 DE 不下发的「深矿·企业重组（钢铁之路）」档（社区观测，见上方常量注释）
        if s.get("Tag", "") == "SolarisSyndicate":
            jobs.extend(_solaris_supplement_job(x) for x in SOLARIS_SUPPLEMENT_JOBS)
        out.append(
            {
                "id": _oid(s.get("_id")),
                "syndicate": display,
                "syndicateKey": s.get("Tag", ""),
                # 世界种子：DE 每窗口下发，各 Syndicate 同值；小帐篷 A/B/C 的
                # 当前赏金由它 + JobManifest 确定性推算（见 core/tents.py）。
                "seed": s.get("Seed"),
                "activation": _iso_of(s, "Activation"),
                "expiry": _iso_of(s, "Expiry"),
                "jobs": jobs,
            }
        )
    return out
