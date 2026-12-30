"""Interactive chat version of the loadout comparison. Simulations always run on the server."""

from __future__ import annotations


from . import damage_engine as de
from . import (
    studio_arcanes,
    studio_builds,
    studio_catalog,
    studio_formation,
)
from . import loadout_session as comparison
from .engine_scope import cast_notice

from .inline_session import is_webchat, session_binding


def authorize(host, event, data):
    if not is_webchat(event) or data["binding"] != session_binding(
        event, host.groups, data["token"]
    ):
        raise ValueError("会话或操作者已变更，请重新发送伤害指令。")


@de.portable_operation
async def compare(host, port, event, data, draft):
    cat = await studio_catalog.get_catalog(host, port, data["engine"])
    if cat.signature != data["signature"]:
        raise de.EngineVersionMismatch("引擎目录已切换，请重新查询。")
    if "bonusElements" not in data and type(draft) is dict:
        # Old messages have no selector. Upgrade them on the next successful comparison.
        weapon = (
            draft.get("settings", {}).get("weapon") if type(draft.get("settings")) is dict else None
        )
        if type(weapon) is int and 0 <= weapon < len(cat.weapons):
            draft = dict(draft)
            for side in ("a", "b"):
                if type(draft.get(side)) is dict:
                    draft[side] = {
                        **draft[side],
                        "bonus": studio_builds.bonus(cat, weapon, data["original"]),
                    }
    pair = studio_builds.requests(cat, data["original"], draft, engine=data["engine"])
    lang = data.get("lang", "zh")
    identity = de.current_portable_identity()
    # Apply the same limit for signed snapshots saved before the notice existed.
    notice = cast_notice(pair[0]["weapon"], pair[0]["fireMode"], lang, identity.fields())
    if notice and notice["blocked"]:
        raise studio_builds.BuildError(notice["text"])
    async with host.damage_engine.replays.slot(wait_timeout=12):
        comparison._check_command(host, event, data["command"])
        await host.damage_engine.ensure_portable(port)
        await comparison._check_engine(port, identity)
        pool = cat.pool(draft["settings"]["weapon"])
        cards = {cat.paths[i]: {"name": cat.caption("items", i, lang)} for i in pool["mods"]}
        try:
            result = await comparison.compare_pair(
                host, event, port, data["command"], identity, pair, cards
            )
        except studio_formation.InfluenceUnavailable as exc:
            raise studio_builds.BuildError(exc.label(lang)) from exc
        comparison._check_command(host, event, data["command"])
        authorize(host, event, data)

    # Derive labels from the verified catalog. Only the validated, small edit is persisted.
    settings = draft["settings"]
    # A successful comparison may also refresh an old v1 picker. Keep the signed
    # ordering and never use a label or an index table supplied by the browser.
    if cat.reviewed and "guide" not in data["book"]:
        result["book"] = await cat.picker(lang, data["engine"])
    foe = settings["target"]
    result.update(
        draft=draft,
        arcaneControls=studio_arcanes.controls(cat, lang, data["engine"]),
        evolutionEffects=cat.effects,
        bonusElements=cat.elements,
        reset=data["reset"]
        if "bonusElements" in data
        else studio_builds.initial(cat, data["original"], engine=data["engine"]),
        request=pair[0],
        weapon=cat.caption("weapons", settings["weapon"], lang),
        enemy=cat.caption("targets", foe, lang) if foe >= 0 else data.get("enemy", ""),
    )

    def label(zh, tc, en):
        return {"tc": tc, "en": en}.get(lang, zh)

    details = result["comparison"]
    for row in details.get("formations", ()):
        if row.get("reason"):
            row["reason"] = studio_formation.reason_text(row, lang)
    for change in details["slots"]:
        for side in ("a", "b"):
            item = change.get(side)
            if isinstance(item, dict) and "path" not in item and item.get("name") == "紫卡":
                item["name"] = label("紫卡", "裂罅 MOD", "Riven")

    for key, title, choice in (
        ("measuredTicks", label("异常每跳算法", "異常每跳算法", "Status tick model"), "M58"),
        (
            "radialClock",
            label("电击与毒气计时", "電擊與毒氣計時", "Electricity and Gas timing"),
            label("共享计时", "共享計時", "Shared clock"),
        ),
    ):
        if draft["a"].get(key) != draft["b"].get(key):
            result["comparison"]["slots"].append(
                {
                    "slot": title,
                    **{
                        k: choice if draft[k].get(key) else label("默认", "預設", "Default")
                        for k in ("a", "b")
                    },
                }
            )
    if draft["a"]["bonus"] != draft["b"]["bonus"]:

        def describe_bonus(side):
            if not draft[side]["bonus"]:
                return None
            key, amount = draft[side]["bonus"]
            name = studio_catalog.progenitor_title(key, lang)
            return f"{name} {amount:g}%"

        result["comparison"]["slots"].append(
            {
                "slot": label("元素加成", "元素加成", "Progenitor bonus"),
                "a": describe_bonus("a"),
                "b": describe_bonus("b"),
            }
        )
    for key, title in (
        ("arcanes", label("赋能", "武器賦能", "Arcane")),
        ("exilus", label("扩展槽", "擴充槽", "Exilus")),
        ("stancePath", label("架势", "架勢", "Stance")),
        ("incarnonChoices", label("进化", "進化", "Evolution")),
    ):
        if pair[0].get(key) != pair[1].get(key):

            def describe(body, key=key):
                value = body.get(key)
                if not value:
                    return None
                if key == "incarnonChoices":
                    return " / ".join(value.values())
                rows = value if isinstance(value, list) else [value]
                return " + ".join(
                    cat.item_caption(row if isinstance(row, str) else row["path"], lang)
                    + ("" if isinstance(row, str) else " R" + str(row["rank"]))
                    + (f" ×{row['stacks']}" if isinstance(row, dict) and "stacks" in row else "")
                    + (
                        f" · {row['uptime'] * 100:g}%"
                        if isinstance(row, dict) and "uptime" in row
                        else ""
                    )
                    for row in rows
                )

            result["comparison"]["slots"].append(
                {"slot": title, "a": describe(pair[0]), "b": describe(pair[1])}
            )
    return result
