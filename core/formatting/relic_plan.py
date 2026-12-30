"""遗物刷取建议与来源提示。"""

from __future__ import annotations

from .. import i18n
from ..card_document import CardPage
from ..ui_messages import ui

from .common import _left, _rarity_display, countdown
from .parts import _piece_state_display
from .relics import _tier_disp, relic_cn


# ---------------------------------------------------------------------------
# 刷取规划卡（「刷 Wisp Prime」）
# ---------------------------------------------------------------------------
_FARM_FISSURE_CAP = 8

_FARM_STORM_CAP = 4


def fmt_farm_plan(
    item: str,
    plan: dict,
    fissures: list[dict],
    *,
    fissure_error: bool = False,
    part_label=None,
    item_name=None,
    semantic: CardPage | None = None,
) -> tuple[str, list[str]]:
    """刷取规划卡：部件 → 遗物 → 最少开哪几把 → 遗物去哪刷 → 现在能开的裂隙。

    Args:
        item: 物品显示名（已按语言换好）。
        plan: ``commands.relic._farm_plan`` 的结果。
        fissures: 建议纪元的当前裂隙 ``[{"tier", "type", "node", "hard", "storm", "quick", "expiry"}]``。
        fissure_error: 裂隙取不到（与「当前没有」分开说）。
        part_label: 部件键 → 卡面部件名；item_name: 中文物品名 → 当前语言写法。
    """
    from .. import drops as _drops

    part_label = part_label or (lambda k: k)
    item_name = item_name or (lambda s: s)
    en = i18n.is_en()
    tc = i18n.uses_tc_pack()
    farm_relic = relic_cn if tc else str
    S = "　"
    parts = plan.get("parts") or []
    picks = plan.get("picks") or []
    n_drop = sum(1 for p in parts if p["state"] == "drop")
    n_varzia = sum(1 for p in parts if p["state"] == "varzia")
    n_vaulted = sum(p["state"] == "vaulted" for p in parts)
    n_unknown = len(parts) - n_drop - n_varzia - n_vaulted
    title = ui("farm.title", v1=item)

    card = semantic or CardPage("farm", "farming", "")
    lines = []
    card.summary(
        lines,
        ui(
            "farm.summary_one" if len(parts) == 1 else "farm.summary",
            total=len(parts),
            drop=n_drop,
            shop=n_varzia,
            vaulted=n_vaulted,
        )
        + (ui("farm.unconfirmed_count", v1=n_unknown) if n_unknown else ""),
    )
    if picks:
        names = ui("common.list_separator").join(farm_relic(p["relic"]) for p in picks)
        card.summary(
            lines,
            ui(
                "farm.crack_one" if len(picks) == 1 else "farm.crack",
                relics=names,
                count=len(picks),
            ),
        )

    card.heading(lines, ui("farm.parts"))
    table = card.table(
        lines,
        ("name", "name", "value", "prose"),
        ui("farm.parts_columns").lstrip(S).split(S),
        aligned=True,
    )
    for p in parts:
        rar = p["rarity"] or ""
        rar_txt = _rarity_display(rar) or "—"
        status = _piece_state_display(p["state"])
        if p["others"] > 0:
            status += ui("farm.more_relics", v1=p["others"])
        table.append(
            lines,
            (part_label(p["key"]), farm_relic(p["relic"]) if p["relic"] else "—", rar_txt, status),
        )

    if picks:
        card.heading(lines, ui("farm.relic_sources"))
        table = card.table(
            lines,
            ("name", "prose", "node", "value"),
            ui("farm.sources_columns").lstrip(S).split(S),
            aligned=True,
        )
        for pk in picks:
            got = ui("common.list_separator").join(part_label(k) for k in pk["keys"])
            if not pk["places"]:
                table.append(lines, (farm_relic(pk["relic"]), got, ui("farm.no_mission"), "—"))
                continue
            head, rot, pct = pk["places"][0]
            where = _drops.place_tc(head) if tc else _drops.place_en(head) if en else head
            rot_txt = ui("farm.rotation", v1=rot) if rot else ""
            table.append(lines, (farm_relic(pk["relic"]), got, where, f"{rot_txt}{pct:g}%"))
        lines.append(ui("farm.other_sources", relic=farm_relic(picks[0]["relic"])))

    tiers = list(plan.get("crack_tiers") or [])
    if tiers:
        tiers_txt = " / ".join(_tier_disp(t) for t in tiers)
        if fissure_error:
            card.summary(lines, ui("farm.fissures_unavailable", v1=tiers_txt))
        elif not fissures:
            card.summary(
                lines,
                ui(
                    "farm.no_open_fissures",
                    tiers=tiers_txt,
                    first_tier=_tier_disp(tiers[0]) if i18n.is_en() else tiers[0],
                ),
            )
        else:
            # 地面裂隙：同纪元 无尽 → 速刷 → 其它（与「开核桃」同一口径），同类里普通在钢铁前；
            # 九重天单独一节、单独排序（srank：地球 / 土星前哨战 → 其它格里尼尔 → Corpus 星域）。
            def _ti(r):
                return tiers.index(r["tier"]) if r["tier"] in tiers else 99

            ground = sorted(
                (r for r in fissures if not r["storm"]),
                key=lambda r: (_ti(r), not r.get("endless"), not r["quick"], r["hard"]),
            )
            storms = sorted(
                (r for r in fissures if r["storm"]),
                key=lambda r: (_ti(r), r.get("srank", 0)),
            )

            def _fis_line(r):
                marks = " ".join(
                    x
                    for x in (
                        ui("fissure.hard_tag") if r["hard"] else "",
                        ui("relic_open.endless") if r.get("endless") else "",
                        ui("relic_open.quick") if r["quick"] else "",
                    )
                    if x
                )
                return (
                    f"· [{_tier_disp(r['tier'])}]{S}{r['type'] or ''}{S}{r['node']}{S}{marks}{S}"
                    + _left(countdown(r["expiry"]))
                )

            head = ui("farm.fissure_columns")
            g_shown = ground[:_FARM_FISSURE_CAP]
            s_shown = storms[:_FARM_STORM_CAP]
            if g_shown:
                lines += [
                    ui("farm.active_fissures", v1=tiers_txt),
                    head,
                    *(_fis_line(r) for r in g_shown),
                ]
                if any(r.get("endless") for r in g_shown):
                    lines.append(ui("farm.endless_note"))
            if s_shown:
                lines += [
                    ui("farm.active_storms", v1=tiers_txt),
                    head,
                    *(_fis_line(r) for r in s_shown),
                    ui("farm.storm_note"),
                ]
            more = len(ground) - len(g_shown) + len(storms) - len(s_shown)
            if more:
                lines.append(ui("farm.more_fissures", v1=more))

    # 注释：只写和这张卡有关的
    if n_vaulted:
        sample = next(p["key"] for p in parts if p["state"] == "vaulted")
        lines.append(ui("farm.vaulted_parts_trade", v1=item_name(sample)))
    if parts and n_vaulted == len(parts):
        lines.append(ui("farm.set_vaulted"))
    if n_varzia:
        lines.append(ui("farm.shop_note"))
    if picks:
        lines.append(ui("farm.sources_note"))
    return title, lines
