"""Offline smoke checks shared by the source checkout and its installable editions."""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core import engine_scope, parser  # noqa: E402
from core.command_catalog import command_index  # noqa: E402
from core.logging_compat import ProfileLogger  # noqa: E402
from core.profile import PROFILE  # noqa: E402
from host.views import select  # noqa: E402
from host.skins import SkinLibrary  # noqa: E402


def verify_commands():
    rows = command_index()
    assert len(rows) == len(parser.COMMAND_ALIASES) == 66
    assert {row["key"] for row in rows} == parser.COMMAND_ALIASES.keys()
    for row in rows:
        assert len(row["examples"]) == 2
        for example in row["examples"]:
            assert parser.parse(example).command == row["key"], (row["key"], example)
    from presentation import card_topics, render
    from presentation.lab_cards.common import _ICONS

    assert card_topics.for_route("natahgasa", "zh")[0] == "shop"
    assert card_topics.topic("NATAHGASA") == "shop"
    for title in ("娜塔喀萨周商店", "娜塔喀萨（Natahgasa）周商店"):
        assert render._card_slug(title) == "NATAHGASA"
    assert _ICONS["NATAHGASA"] == _ICONS["ACRITHIS"] == "IconGift"
    assert not PROFILE.prefixes
    print("[PASS] 66 commands, 132 direct examples")


def verify_local_names():
    from importlib import import_module
    from core import formatters, i18n
    from core.commands.base import Reply
    from core.commands.rotations import RotationCommands, _append_weapon_rows, _variant_labels_zh
    from core.card_document import CardPage, CardSemantics
    from core.formatting.merchants import _acrichis_vendor_name, _natahgasa_vendor_name
    from core.formatting.steel import _shop_name

    def check_alias(reply, route, name, alias):
        page = reply.card_page()
        assert page is not None and alias not in "".join(reply.lines)
        assert len(page.search_terms) == 1
        index = next(iter(page.search_terms))
        assert page.search_terms[index] == alias and name in reply.lines[index]
        if any(v.name == "query-board" for v in PROFILE.views):
            board = import_module(f"{PROFILE.shell}.query_document")
            out = dict(rows=[], notes=[], summary=[], masked=False)
            board._read_page(out, reply, route, 0, reply.title, reply.lines, False)
            hits = [r for r in out["rows"] if alias == r.get("terms")]
            assert len(hits) == 1 and name in hits[0]["cells"][0]
            assert alias not in "".join(hits[0]["cells"])

    with i18n.use_lang("zh"):
        assert _natahgasa_vendor_name() == "娜塔喀萨"
        assert _acrichis_vendor_name() == "言录使"
        assert _variant_labels_zh("Boar", "Boar / Prime") == "Prime"
        assert _variant_labels_zh("Gorgon", "Gorgon / Wraith / Prisma") == "亡魂 · 棱晶"
        assert _variant_labels_zh("Boar", "Boar / Future") == "Future"
        assert _shop_name("颅骨幻纹（Crania Ephemera）") == "颅骨幻纹"
        for label in ("裂罅破解器（每周限购 1）", "任务（UTC）", "示例（Player）"):
            assert _shop_name(label) == label
        for route, label, alias in (
            ("tenet", "信条·集议", "Tenet Agendus"),
            ("coda", "终幕·蚂蟥", "Coda Hirudo"),
        ):
            page = CardPage(route, "rotation", "")
            lines = []
            page.heading(lines, "◆ 本轮武器")
            _append_weapon_rows(lines, [{"cn": label, "en": alias}], page)
            reply = Reply("轮换", lines, semantic=CardSemantics((page,)))
            check_alias(reply, route, label, alias)
            RotationCommands()._with_note(reply, "※ 已复核")
            check_alias(reply, route, label, alias)
        page = CardPage("synthtargets", "synthesis", "")
        title, lines = formatters.fmt_synth_targets(
            [
                dict(
                    active=True,
                    name="Ancient Disruptor",
                    node="Tikal",
                    type="Excavation",
                    faction="Infested",
                ),
                dict(active=True, name="Unknown Target", node="Hepit", type="Capture"),
            ],
            semantic=page,
        )
        assert "Unknown Target" in lines[-1] and "Infested" in lines[-2]
        check_alias(
            Reply(title, lines, semantic=CardSemantics((page,))),
            "synthtargets",
            "远古干扰者",
            "Ancient Disruptor",
        )
    with i18n.use_lang("en"):
        assert _natahgasa_vendor_name() == "Natahgasa"
        assert _acrichis_vendor_name() == "Acrithis"
        assert _shop_name("颅骨幻纹（Crania Ephemera）") == "Crania Ephemera"
    print("[PASS] localized names, search aliases, refresh alignment and variants")


def verify_identity():
    calls = []
    sink = SimpleNamespace(info=lambda *a, **kw: calls.append((a, kw)))
    ProfileLogger(sink, PROFILE.log_prefix).info("request %s", 1)
    assert calls[0][0] == (f"[{PROFILE.log_prefix}] request %s", 1)
    module = select()
    assert module.__class__.__module__ == PROFILE.shell + ".bundle"
    assert set(module.routes) == {
        PROFILE.action_id(action) for item in PROFILE.views for action in item.actions
    }
    page = (ROOT / "pages/sdjk/index.html").read_bytes()
    assert page == (ROOT / "views/00-sdjk/index.html").read_bytes()
    if "--projected" in sys.argv:
        for section in (b"skinCenter", b"projectLinks", b"resourceCenter"):
            assert page.count(b'id="' + section + b'"') == 1, section
        assert page.count(b"function srcLinkRow(") == 1
        assert page.count(b"function renderProjectLinks(") == 1
        assert {p.name for p in ROOT.glob("ui_*") if p.is_dir()} == {PROFILE.shell}
        assert {p.name for p in (ROOT / "views").iterdir() if p.is_dir()} == {
            v.name for v in PROFILE.views
        }
    for item in PROFILE.views:
        assert (ROOT / "views" / item.name / "index.html").is_file()
    print(f"[PASS] {len(PROFILE.views)} views and {len(module.routes)} actions")
    return module


def verify_capabilities():
    fingerprints = (engine_scope.ORDERED_POOL_FINGERPRINT, engine_scope.FORTIFIER_POOL_FINGERPRINT)
    engines = [{"buildLabel": "45.0.2", "engineFingerprint": fp} for fp in fingerprints]
    assert len(set(fingerprints)) == 2 and all(map(engine_scope.pool_option, engines))
    assert not engine_scope.pool_option(dict(engines[1], buildLabel="unknown"))
    assert not engine_scope.pool_option(dict(engines[0], engineFingerprint="unknown"))
    assert tuple(e["engineFingerprint"] for e in engines) == fingerprints
    from core.tau_terms import picker_model_hint, model_hint

    chip = engine_scope.CHIPFLIP
    assert "+150%" in model_hint("shotguncrossbuff", "en")
    for lang in ("zh", "tc", "en"):
        assert "+150%" in picker_model_hint(chip, "Shotgun Chipflip", lang, engines[1])
    assert not picker_model_hint(chip, "Unknown", "en", engines[1])
    assert not picker_model_hint(chip, "Shotgun Chipflip", "en", None)
    print("[PASS] distinct engine identities, shared capabilities")


def verify_clock_data():
    from datetime import datetime, timezone
    from core import card_text, formatters

    row = "· A　　C　"
    assert card_text._plain_parts("", [row], "", keep_columns=True)[1] == [row]
    assert card_text._plain_parts("", [row], "")[1] == ["· A　C"]
    end = datetime(2091, 1, 1, 10, 21, 5, tzinfo=timezone.utc)
    expected = int(end.timestamp() * 1000)
    clocks = {}
    title, lines = formatters.fmt_cetus(
        {"_name": "cetus", "state": "day", "expiry": end.isoformat()}, ticks=clocks
    )
    assert (title, lines) == formatters.fmt_cetus(
        {"_name": "cetus", "state": "day", "expiry": end.isoformat()}
    )
    assert list(clocks.values()) == [{"phase": "ends", "at": expected}]
    assert lines[next(iter(clocks))].startswith("· ")
    timers = {}
    formatters.fmt_timers(
        [("夜灵平野", None), ("钢铁侵蚀", None), ("虚空奸商", {"activation": end.isoformat()})],
        ticks=timers,
        failures={"钢铁侵蚀"},
    )
    assert {v["phase"] for v in timers.values()} == {"arrival", "failed", "missing"}
    assert next(v.get("at") for v in timers.values() if v["phase"] == "arrival") == expected
    print("[PASS] column positions, source deadlines and missing/failed clocks")


def verify_historical_traits():
    from unittest.mock import patch
    from core import riven_analysis as analysis
    from core.commands.riven import _legacy_disposition_interval

    factors = analysis.weapon_stat_multipliers("Coda Motovore")
    for cls, magnitude, scale in (("archgun", 66.8, {}), ("melee", 533.3, factors)):
        before = dict(scale)
        lo, hi = _legacy_disposition_interval(
            [("impact_damage", magnitude)], [], cls, (2, 0), scale
        )
        assert lo <= 0.75 <= hi and scale == before
    assert _legacy_disposition_interval([("slash_damage", 99.9)], [], "pistol", (3, 0), {}) == (
        None,
        None,
    )
    # Simulate a future physical-base change in isolation. The archive may explain a
    # warning, but must never overwrite the actual values or the active profile.
    raw = [("slash_damage", 89.1)]
    with patch.object(analysis, "_base_value", return_value=180.0):
        lo, hi = _legacy_disposition_interval(raw, [], "pistol", (2, 0), {})
        assert lo <= 0.75 <= hi and raw == [("slash_damage", 89.1)]
    print("[PASS] historical screenshot warning and weapon-specific multipliers")


def verify_group_delivery_scope(bundle):
    from core.push import PushDaemon
    from core.store import Subscription
    from host.panel.subscriptions import subscriptions

    shared = "fixture:GroupMessage:sample"
    member = "fixture:GroupMessage:member_sample"
    enabled = {shared}
    context = SimpleNamespace(
        get_platform_inst=lambda pid: SimpleNamespace(meta=lambda: SimpleNamespace(name="webchat")),
        get_config=lambda *, umo: {"plugin_set": [PROFILE.plugin_id] if umo in enabled else []},
    )
    plugin = SimpleNamespace(context=context, cfg={}, lab_push_enabled=True)
    plugin._push_restriction = lambda address: bundle.push_restriction(plugin, address)
    items = [Subscription(member, "pc", "裂隙", group_key=shared)]
    subs = SimpleNamespace(all=lambda: items)

    def summary():
        (row,) = subscriptions(subs, plugin=plugin)["sessions"]
        assert member not in str(row)
        return row

    blocked = "push.profile_unavailable"
    assert summary()["push_block"] == blocked
    items.append(Subscription(shared, "pc", "突击"))
    row = summary()
    assert row["can_push"] and row["subs"][0]["push_block"] == blocked
    assert not row["subs"][1].get("push_block")
    enabled.add(member)
    assert all(not s.get("push_block") for s in summary()["subs"])
    enabled.clear()
    assert not summary()["can_push"]

    def unavailable(_address):
        raise OSError("read failed")

    daemon = PushDaemon.__new__(PushDaemon)
    daemon.can_push = None
    daemon.groups = SimpleNamespace(get=unavailable)
    assert daemon._group_on(shared) is False
    print("[PASS] separate member routes and unreadable group switches")


def verify_destination_policy(bundle):
    """重启、切换路由和覆盖目标会话时都要重新核对启用范围。"""
    from core.ui_messages import push_notice

    active = PROFILE.plugin_id
    origin = "fixture:GroupMessage:member_sample"
    adapter = SimpleNamespace(
        meta=lambda: SimpleNamespace(name="qq_official", support_proactive_message=True),
        _session_scene={"sample": "group"},
        _allow_group_proactive_send=True,
    )
    dest = SimpleNamespace(get_platform_inst=lambda pid: adapter if pid == "fixture" else None)
    plugin = SimpleNamespace(context=dest, lab_push_enabled=True, cfg={})
    settings = {}

    def live(*, umo):
        assert umo == origin
        return settings

    dest.get_config = live
    for config, allow in (
        ({}, True),
        ({"plugin_set": [active]}, True),
        ({"plugin_set": []}, False),
        ({"plugin_set": ["other"]}, False),
        ({"plugin_set": ["*"], "disabled_plugins": [active]}, False),
        ({"plugin_set": [active], "disabled_plugins": [active]}, False),
        ({"plugin_set": [active], "disabled_plugins": ["other"]}, True),
        ({"plugin_set": active}, False),
        ({"plugin_set": None}, False),
        ({"plugin_set": ["*"], "disabled_plugins": "bad"}, False),
        ({"plugin_set": ["*"]}, True),
    ):
        settings.clear()
        settings.update(config)
        assert bundle.allow_push(plugin, origin) is allow, config
        blocked = bundle.push_restriction(plugin, origin)
        assert blocked == (None if allow else "push.profile_unavailable")
        if blocked:
            assert "配置" in push_notice(blocked)

    def unavailable(*, umo):
        raise RuntimeError("unavailable")

    dest.get_config = unavailable
    assert not bundle.allow_push(plugin, origin)
    dest.get_config = lambda **kwargs: None
    assert not bundle.allow_push(plugin, origin)
    dest.get_config = live
    assert bundle.allow_push(plugin, origin)
    print("[PASS] destination profile, allowlist, overrides, errors and recovery")


async def verify_push_policy(bundle):
    """两种独立安装包的真实投递判断与聊天写入。"""
    from core.commands.dun import upsert_chat_subscription
    from core.store import GroupStore, SubscriptionStore
    from host.panel.subscriptions import subscriptions

    with TemporaryDirectory() as folder:
        origin = "fixture:GroupMessage:sample"
        plugin = SimpleNamespace(
            cfg={},
            groups=GroupStore(Path(folder) / "groups.json"),
            subs=SubscriptionStore(Path(folder) / "subs.json"),
        )
        plugin._push_restriction = lambda address: bundle.push_restriction(plugin, address)
        event = SimpleNamespace(unified_msg_origin=origin, get_sender_id=lambda: "sample-member")
        await plugin.groups.set_switch(origin, "push", True)
        restricted = PROFILE.shell == "ui_modern"
        cases = (
            ("qq_official", False, "push.disabled"),
            ("qq_official_webhook", False, "push.disabled"),
            ("qq_official", True, None),
            ("qq_official_webhook", True, None),
            ("unrecognized", True, "push.replies_only"),
            ("", True, "push.replies_only"),
            ("webchat", False, "push.disabled"),
            ("webchat", True, None),
            ("aiocqhttp", True, None),
        )
        for platform, enabled, restriction in cases:
            meta = SimpleNamespace(name=platform)
            plugin.context = SimpleNamespace(
                get_platform_inst=lambda pid, m=meta: (
                    SimpleNamespace(meta=lambda: m) if pid == "fixture" else None
                )
            )
            plugin.lab_push_enabled = enabled
            if not restricted and restriction == "push.disabled":
                restriction = None
            allowed = restriction is None
            assert bundle.allow_push(plugin, origin) is allowed
            assert bundle.push_restriction(plugin, origin) == (None if allowed else restriction)
            before = [s.to_dict() for s in plugin.subs.all()]
            outcome = await upsert_chat_subscription(plugin, event, "pc", "裂隙", ["生存", "1小时"])
            if allowed:
                assert outcome.receipt.sid and len(plugin.subs.all()) == 1
            else:
                assert outcome.raw_text and before == [s.to_dict() for s in plugin.subs.all()]
        for name in ("qq_official", "qq_official_webhook"):
            meta.name = name
            plugin.lab_push_enabled = True
            meta.support_proactive_message = True
            assert bundle.allow_push(plugin, origin)
            assert not bundle.allow_push(plugin, "missing:GroupMessage:sample")
            for reported in (False, "true", 1):
                meta.support_proactive_message = reported
                assert bundle.push_restriction(plugin, origin) == "push.replies_only"
                before = [s.to_dict() for s in plugin.subs.all()]
                outcome = await upsert_chat_subscription(
                    plugin, event, "pc", "裂隙", ["生存", "1小时"]
                )
                assert outcome.raw_text and before == [s.to_dict() for s in plugin.subs.all()]
            meta.support_proactive_message = True
            adapter = SimpleNamespace(
                meta=lambda: meta, _session_scene={}, _allow_group_proactive_send=True
            )
            plugin.context.get_platform_inst = lambda pid, obj=adapter: (
                obj if pid == "fixture" else None
            )
            saved = [s.to_dict() for s in plugin.subs.all()]
            assert bundle.push_restriction(plugin, origin) == "push.qq_waiting"
            assert bundle.push_restriction(plugin, "fixture:FriendMessage:sample") is None
            assert [s.to_dict() for s in plugin.subs.all()] == saved
            adapter._session_scene["sample"] = "channel"
            assert bundle.push_restriction(plugin, origin) == "push.replies_only"
            adapter._session_scene["sample"] = "group"
            assert bundle.allow_push(plugin, origin)
            assert bundle.allow_push(plugin, "fixture:GroupMessage:user_sample")
            adapter._allow_group_proactive_send = False
            assert not bundle.allow_push(plugin, origin)
            adapter._allow_group_proactive_send = True
        plugin.lab_push_enabled = False
        plugin.cfg["lab_push_enabled"] = True
        block = "push.reload" if restricted else None
        assert plugin._push_restriction(origin) == block
        session = subscriptions(plugin.subs, plugin.groups, plugin=plugin)["sessions"][0]
        assert session["can_push"] == (not restricted) and session["push_block"] == block
        print("[PASS] notification policy, subscription writes and panel state")


async def verify_cards(bundle):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        host = SimpleNamespace(renderer=bundle.renderer(root / "cards"), cfg={}, data_dir=root)
        library = SkinLibrary(host)
        try:
            first = library.status()
            assert first["active"] == PROFILE.default_skin
            assert len(first["rows"]) == 4
            assert library.available(first["active"])
            for row in first["rows"]:
                if row["available"]:
                    image = library.preview(row["id"], "fissures")
                    assert image.startswith("data:image/png;base64,iVBOR")
            assert not list((root / "cards").glob("*.png"))
            body = {"op": "select", "id": first["active"], "revision": first["revision"]}
            changed = await library.apply(body)
            assert changed["revision"] > first["revision"]
            try:
                await library.apply(body)
            except ValueError:
                pass
            else:
                raise AssertionError("Stale selection accepted")
            print("[PASS] sample render, temporary files, stale requests")
        finally:
            await library.manager.close()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run the distribution checks without -O or PYTHONOPTIMIZE.")
    verify_commands()
    verify_local_names()
    verify_capabilities()
    verify_historical_traits()
    verify_clock_data()
    assembly = verify_identity()
    verify_group_delivery_scope(assembly)
    verify_destination_policy(assembly)
    asyncio.run(verify_push_policy(assembly))
    asyncio.run(verify_cards(assembly))
    if "--projected" in sys.argv:
        # Run from the chosen checkout, with one isolated interpreter per feature.
        for suite in (
            "core_boundary",
            "source_boundaries",
            "player_tools",
            "activity_plan",
            "source_status",
            "workshop",
            "interface_pack",
        ):
            test = ROOT / "tests" / f"test_{suite}.py"
            subprocess.run([sys.executable, "-B", str(test)], check=True, cwd=ROOT, timeout=150)
            print(f"[PASS] {test.name}")
