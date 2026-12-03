"""从 wm 私览入口到宿主 HTTP session 的离线契约。"""

from __future__ import annotations

import asyncio
import socket
import sys
import unittest
from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import messaging
from core.commands.base import Reply
from core.commands.market import MarketCommands
from core.messaging import MessagingBridge, PriceCardDelivery as Delivery
from core.parser import parse
from core.qq_price_card import PRIVATE_HINT, build_tuwen
from core.render import text_card


DETAIL = "https://market.example/items/fixture_barrel"
COVER = "https://assets.example/fixture.png"
ARGS = {"url": DETAIL, "pic_url": COVER}
STAMP = "2026-01-01T08:00:00+08:00"
OWNER = "fixture-owner"
GROUP = "fixture-group"
MSG = "fixture-message"
USER_PATH = f"/v2/users/{OWNER}/messages"
GROUP_PATH = f"/v2/groups/{GROUP}/messages"


class Route:
    def __init__(self, method, path, is_sandbox=False, **parameters):
        self.method, self.path = method, path
        self.is_sandbox, self.parameters = is_sandbox, parameters

    @property
    def url(self):
        host = "sandbox.example" if self.is_sandbox else "api.example"
        return f"https://{host}" + self.path.format_map(self.parameters)


class Session:
    def __init__(self):
        self.posts = []
        self.responses = deque()
        self.gate = None

    @asynccontextmanager
    async def request(self, method, url, *, headers, timeout, json, allow_redirects=True):
        self.posts.append((method, url, json, headers, timeout, allow_redirects))
        if self.gate:
            await self.gate.wait()
        result = self.responses.popleft() if self.responses else (200, {"id": "fixture-sent"})
        if isinstance(result, Exception):
            raise result
        status, body = result
        yield NS(status=status, json=AsyncMock(return_value=body))


class BotHttp:
    def __init__(self, session):
        self._session = session
        self._headers = None
        self.timeout = 9
        self.is_sandbox = True

    async def check_session(self):
        self._headers = {"Authorization": "fixture-auth", "X-Union-Appid": "fixture-app"}

    async def request(self, route, retry_time=0, **kwargs):
        # 对照 1.2.1 的重置重试：误走此入口时，物理次数断言会检测到额外 POST。
        if retry_time > 2:
            return
        await self.check_session()
        route.is_sandbox = self.is_sandbox
        try:
            async with self._session.request(
                method=route.method,
                url=route.url,
                headers=self._headers,
                timeout=self.timeout,
                **kwargs,
            ) as response:
                return await response.json()
        except ConnectionResetError:
            await self.request(route, retry_time + 1, **kwargs)
        except TimeoutError:
            return None


class BotAPI:
    def __init__(self, http):
        self._http = http

    async def post_c2c_message(
        self,
        openid,
        msg_type=0,
        content=None,
        embed=None,
        ark=None,
        message_reference=None,
        media=None,
        msg_id=None,
        msg_seq=1,
        event_id=None,
        markdown=None,
        keyboard=None,
    ):
        payload = locals()
        payload.pop("self")
        return await self._http.request(
            Route("POST", "/v2/users/{openid}/messages", openid=openid), json=payload
        )

    async def post_group_message(
        self,
        group_openid,
        msg_type=0,
        content=None,
        embed=None,
        ark=None,
        message_reference=None,
        media=None,
        msg_id=None,
        msg_seq=1,
        event_id=None,
        markdown=None,
        keyboard=None,
    ):
        payload = locals()
        payload.pop("self")
        return await self._http.request(
            Route("POST", "/v2/groups/{group_openid}/messages", group_openid=group_openid),
            json=payload,
        )


class GroupMessage:
    pass


class C2CMessage:
    pass


class DirectMessage:
    pass


class Event:
    """按适配器的原事件、发送者、平台客户端映射创建入站夹具。"""

    def __init__(self, bot, kind=GroupMessage, msg_id=MSG, platform="qq_official"):
        self.bot, self.platform = bot, platform
        self.instance, self.sender = "fixture-instance", OWNER
        group = GROUP if kind is GroupMessage else ""
        raw = kind()
        raw.id, raw.timestamp, raw._api = msg_id, STAMP, bot.api
        if group:
            raw.group_openid = group
            raw.author = NS(member_openid=OWNER, user_openid="fixture-decoy")
        else:
            raw.author = NS(user_openid=OWNER, member_openid="fixture-decoy")
        self.message_obj = NS(
            message_id=msg_id,
            raw_message=raw,
            group_id=group,
            session_id=group or OWNER,
        )

    def get_platform_name(self):
        return self.platform

    def get_platform_id(self):
        return self.instance

    def get_sender_id(self):
        return self.sender

    def is_private_chat(self):
        return not self.message_obj.group_id


class Market(MarketCommands):
    page_size = 5

    def __init__(self):
        self.item = {"url_name": "fixture_set", "zh": "示例一套", "tags": ["set"]}
        self.part = {"url_name": "fixture_barrel", "zh": "示例枪管", "tags": ["component"]}
        order = {
            "order_type": "sell",
            "quantity": 2,
            "platinum": 12,
            "mod_rank": 3,
            "user": {"status": "ingame", "ingame_name": "FixtureTrader"},
        }
        self.orders = [
            dict(order, order_type="buy", platinum=30),
            dict(order, mod_rank=1),
            dict(order, visible=False),
            order,
            dict(order, platinum=25, quantity=1),
        ]
        self.client = NS(
            resolve_wm_exact=AsyncMock(return_value=None),
            resolve_wm_item=AsyncMock(return_value=self.item),
            wm_set_parts=AsyncMock(return_value=[self.part]),
            wm_orders=AsyncMock(return_value=(self.orders, {})),
        )


class Contract(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.market = Market()
        self.session = Session()
        self.http = BotHttp(self.session)
        self.bot = NS(api=BotAPI(self.http))
        self.event = Event(self.bot)
        self.now = datetime.fromisoformat(STAMP).astimezone(timezone.utc).timestamp()
        self.adapter = NS(get_client=lambda: self.bot)
        self.context = NS(get_platform_inst={"fixture-instance": self.adapter}.get)
        self.bridge = MessagingBridge(self.context)
        modules = {
            "botpy.message": NS(GroupMessage=GroupMessage, C2CMessage=C2CMessage),
            "botpy.http": NS(Route=Route),
        }
        self.enter_patch(patch.object(MessagingBridge, "_sdk", staticmethod(modules.get)))
        self.enter_patch(patch.object(messaging.metadata, "version", return_value="1.2.1"))
        self.enter_patch(patch.object(messaging, "time", NS(time=lambda: self.now)))
        self.enter_patch(
            patch.object(socket.socket, "connect", side_effect=AssertionError("禁止外网"))
        )
        self.enter_patch(
            patch.object(socket, "getaddrinfo", side_effect=AssertionError("禁止 DNS"))
        )

    def enter_patch(self, patcher):
        patcher.start()
        self.addCleanup(patcher.stop)

    async def quote(self, event=None, command="wm 私览 示例 枪管 3级 2个"):
        return await self.market._h_wm(parse(command), event or self.event, "pc")

    async def deliver(self, event=None, *, reply=None, **assets):
        event = event or self.event
        reply = reply or await self.quote(event)
        return await self.bridge.send_price_card(event, reply, **(assets or ARGS))

    def expected_card(
        self,
        seq=10001,
        msg=MSG,
        title="示例枪管 在售单（第1/1页，共1条）",
        desc="PC · 最低价：12p｜在线中位 12p｜在线合计 1 单（共 1 单） · 只列 3 级的单",
    ):
        return {
            "msg_id": msg,
            "msg_seq": seq,
            "msg_type": 8,
            "card": {
                "type": "tuwen",
                "content": {"title": title, "description": desc, **ARGS},
            },
        }

    def assert_post(self, index, path, body):
        self.assertEqual(
            self.session.posts[index],
            (
                "POST",
                "https://sandbox.example" + path,
                body,
                {"Authorization": "fixture-auth", "X-Union-Appid": "fixture-app"},
                9,
                False,
            ),
        )

    async def test_group_friend_and_direct_use_original_sender_and_source_id(self):
        for kind in (GroupMessage, C2CMessage):
            msg = "source-" + kind.__name__
            event = Event(self.bot, kind, msg)
            reply = await self.quote(event)
            q = reply.price_card
            self.assertEqual(
                (q.slug, q.platform, q.buy, q.rank), ("fixture_barrel", "pc", False, 3)
            )
            self.assertEqual(q.orders, (self.market.orders[3],))
            self.assertIn("FixtureTrader", q.fallback_text)
            self.assertEqual(
                reply.raw_text, PRIVATE_HINT if kind is GroupMessage else q.fallback_text
            )
            self.assertEqual(reply.actions, [])
            self.assertEqual(await self.deliver(event, reply=reply), Delivery.SENT)
            self.assert_post(-1, USER_PATH, self.expected_card(msg=msg))
        self.assertEqual(len(self.session.posts), 2)
        self.assertEqual(self.market.client.wm_orders.await_count, 2)
        self.market.client.wm_orders.assert_awaited_with("fixture_barrel", "pc")

    async def test_same_wm_queries_plain_text_whisper_and_batch_paths(self):
        plain = await self.quote(command="wm 示例 枪管 3级 2个")
        calls = {k: list(m.await_args_list) for k, m in vars(self.market.client).items()}
        for mock in vars(self.market.client).values():
            mock.reset_mock()
        preview = await self.quote()
        self.assertEqual(calls, {k: m.await_args_list for k, m in vars(self.market.client).items()})
        self.assertEqual(
            preview.price_card.fallback_text,
            text_card(plain.title, plain.lines, plain.footer, semantic=plain.card_page()),
        )
        self.assertEqual(
            await self.bridge.send_price_card(self.event, plain, **ARGS), Delivery.FALLBACK
        )
        for cmd in ("wm 示例 枪管 -r", "wm 合购 示例*2,样本"):
            a = await self.quote(command=cmd)
            b = await self.quote(command=cmd.replace("wm ", "wm 私览 "))
            self.assertIs(type(a), Reply)
            self.assertEqual(a, b)
        self.assertEqual(self.session.posts, [])

    async def test_buy_and_empty_quoted_item_and_literal_prefix(self):
        self.market.client.resolve_wm_item.return_value = self.market.part
        for msg, cmd, title, desc in (
            (
                "buy",
                'wm 私览 "收购" 收购',
                "示例枪管 收购单（第1/1页，共1条）",
                "PC · 最高价：30p｜在线中位 30p｜在线合计 1 单（共 1 单）",
            ),
            (
                "empty",
                "wm 私览 示例 8级",
                "示例枪管 在售单（第1/1页，共0条）",
                "PC · 原因：没有符合条件的在售单 · 只列 8 级的单",
            ),
        ):
            event = Event(self.bot, C2CMessage, msg)
            reply = await self.quote(event, cmd)
            if msg == "buy":
                self.market.client.resolve_wm_item.assert_awaited_with("收购")
            self.assertEqual(await self.deliver(event, reply=reply), Delivery.SENT)
            self.assert_post(-1, USER_PATH, self.expected_card(msg=msg, title=title, desc=desc))
        plain = await self.quote(command='wm "私览"')
        self.assertIs(type(plain), Reply)
        self.assertEqual(len(self.session.posts), 2)

    async def test_no_friend_one_safe_original_group_prompt(self):
        reply = await self.quote()
        self.session.responses.append((403, {"code": 40054004}))
        self.assertEqual(await self.deliver(reply=reply), Delivery.NO_FRIEND)
        self.assertEqual(await self.deliver(reply=reply), Delivery.UNKNOWN)
        self.assertEqual(len(self.session.posts), 2)
        self.assert_post(0, USER_PATH, self.expected_card())
        self.assert_post(
            1, GROUP_PATH, {"msg_id": MSG, "msg_seq": 10002, "msg_type": 0, "content": PRIVATE_HINT}
        )
        self.session.responses.append((400, {"code": 40054004}))
        self.assertEqual(
            await self.deliver(Event(self.bot, C2CMessage, "direct")), Delivery.NO_FRIEND
        )
        self.assertEqual(len(self.session.posts), 3)

    async def test_cross_instance_changed_sender_and_unbound_raw_are_refused(self):
        for change in (
            lambda e: setattr(e, "instance", "other-instance"),
            lambda e: setattr(e, "sender", "other-owner"),
            lambda e: setattr(e.message_obj.raw_message.author, "member_openid", "other-owner"),
            lambda e: setattr(e.message_obj, "group_id", "other-group"),
            lambda e: setattr(e.message_obj.raw_message, "_api", BotAPI(self.http)),
            lambda e: setattr(e.message_obj.raw_message, "id", "other-message"),
            lambda e: setattr(e.message_obj.raw_message, "timestamp", "2026-01-01T07:59:59+08:00"),
            lambda e: setattr(e, "bot", NS(api=e.bot.api)),
        ):
            event = Event(self.bot)
            reply = await self.quote(event)
            change(event)
            self.assertEqual(await self.deliver(event, reply=reply), Delivery.REFUSED)
        event = Event(self.bot)
        other = Event(self.bot)
        self.assertEqual(await self.deliver(other, reply=await self.quote(event)), Delivery.REFUSED)
        event.instance = "other-instance"
        self.assertEqual(await self.deliver(event), Delivery.REFUSED)
        self.assertEqual(self.session.posts, [])

    async def test_channel_onebot_and_unknown_sdk_safe_fallback(self):
        for event in (Event(self.bot, DirectMessage), Event(self.bot, platform="aiocqhttp")):
            reply = await self.quote(event)
            self.assertEqual(await self.deliver(event, reply=reply), Delivery.FALLBACK)
            self.assertEqual(
                reply.raw_text,
                reply.price_card.fallback_text if event.is_private_chat() else PRIVATE_HINT,
            )
        with patch.object(messaging.metadata, "version", return_value="2.0"):
            self.assertEqual(await self.deliver(), Delivery.FALLBACK)
        self.assertEqual(self.session.posts, [])

    async def test_missing_cover_falls_back_to_private_plain_text(self):
        reply = await self.quote()
        result = await self.deliver(reply=reply, url=DETAIL, pic_url="")
        self.assertEqual(result, Delivery.TEXT_SENT)
        self.assertEqual(len(self.session.posts), 1)
        self.assert_post(
            0,
            USER_PATH,
            {
                "msg_type": 0,
                "msg_id": MSG,
                "msg_seq": 10001,
                "content": reply.price_card.fallback_text,
            },
        )

    async def test_plain_group_fallback_through_unified_output(self):
        from test_message_output import Event as OutputEvent, body_parts, consume, new_plugin

        host = new_plugin()
        host._messaging = None
        host.client = self.market.client
        host.page_size = 5
        parsed = parse("wm 私览 示例 枪管 -t")
        event = OutputEvent(platform="aiocqhttp")
        results = await consume(host, event, host._dispatch(host._h_wm, parsed, event, "pc"))
        self.assertEqual(body_parts(results), [PRIVATE_HINT])
        self.assertTrue(event.stopped)

    async def test_unconfirmed_group_receipt_blocks_private_delivery(self):
        self.session.responses.append(TimeoutError())
        with self.assertRaises(RuntimeError):
            await self.bridge.send_literal(self.event, "查询中", qq_passive=True)
        self.assertEqual(await self.deliver(), Delivery.UNKNOWN)
        self.assertEqual(len(self.session.posts), 1)

    async def test_ordinary_qq_markdown_can_fall_back_after_known_rejection(self):
        class ForbiddenError(Exception):
            pass

        self.session.responses.append(ForbiddenError())
        outcome = await self.bridge.send_markdown(self.event, "正文")
        self.assertTrue(outcome.fallback)
        self.assertTrue(await self.bridge.send_literal(self.event, "正文", qq_passive=True))
        self.assertEqual([post[2]["msg_seq"] for post in self.session.posts], [10001, 10002])

    def test_card_field_limits_and_https_validation(self):
        base = {"title": "甲", "description": "乙", **ARGS}
        for key, maximum in (("title", 50), ("description", 200), ("url", 1024), ("pic_url", 1024)):
            start = "https://assets.example/" if key in ARGS else ""
            limit = start + "字" * (maximum - len(start))
            for value in (base[key], limit):
                self.assertEqual(build_tuwen(**{**base, key: value})["card"]["content"][key], value)
            for value in ("", limit + "字", None):
                self.assertIsNone(build_tuwen(**{**base, key: value}))
        for invalid in (
            "http://assets.example/x",
            "https:///x",
            "https://user@assets.example/x",
            "https://assets.example:bad/x",
            "https://assets.example:65536/x",
            "https://bad host.example/x",
            "https://x..example/x",
            "https://assets.example/%xy",
            "https://assets.example/\n",
            "file:///cover",
            "https://assets.example\\@market.example/x",
        ):
            for field in ARGS:
                self.assertIsNone(build_tuwen(**{**base, field: invalid}))

    async def test_shared_budget_last_slot_and_no_friend_without_prompt(self):
        for kind, limit in ((GroupMessage, 5), (C2CMessage, 4)):
            event = Event(self.bot, kind, kind.__name__)
            for _ in range(limit - 1):
                self.assertTrue(await self.bridge.send_literal(event, "查询中", qq_passive=True))
            if kind is GroupMessage:
                self.session.responses.append((403, {"code": 40054004}))
            self.assertEqual(
                await self.deliver(event),
                Delivery.NO_FRIEND if kind is GroupMessage else Delivery.SENT,
            )
            self.assertEqual(len(self.session.posts), limit)
            self.assertEqual(
                [p[2]["msg_seq"] for p in self.session.posts], list(range(10001, 10001 + limit))
            )
            self.assert_post(
                -1, USER_PATH, self.expected_card(msg=kind.__name__, seq=10000 + limit)
            )
            self.session.posts.clear()

    async def test_budget_exhausted_before_preview(self):
        for kind, limit in ((GroupMessage, 5), (C2CMessage, 4)):
            event = Event(self.bot, kind, kind.__name__)
            for _ in range(limit):
                self.assertTrue(await self.bridge.send_literal(event, "查询中", qq_passive=True))
            self.assertEqual(await self.deliver(event), Delivery.EXHAUSTED)
            self.assertEqual(len(self.session.posts), limit)
            self.session.posts.clear()

    async def test_60_minute_boundary_and_expiry_during_authentication(self):
        self.now += 3599.999
        self.assertEqual(await self.deliver(), Delivery.SENT)
        self.now += 0.001
        self.assertEqual(await self.deliver(Event(self.bot, msg_id="late")), Delivery.EXPIRED)
        self.now -= 1
        check_session = self.http.check_session

        async def tick():
            await check_session()
            self.now += 1

        with patch.object(self.http, "check_session", tick):
            self.assertEqual(
                await self.deliver(Event(self.bot, msg_id="slow-auth")), Delivery.EXPIRED
            )
        self.assertEqual(len(self.session.posts), 1)

    async def test_concurrent_double_click_and_plugin_reload(self):
        self.session.gate = asyncio.Event()
        reply = await self.quote()
        first = asyncio.create_task(self.deliver(reply=reply))
        await asyncio.sleep(0)
        try:
            self.assertEqual(await self.deliver(reply=reply), Delivery.UNKNOWN)
        finally:
            self.session.gate.set()
        self.assertEqual(await first, Delivery.SENT)
        await self.bridge.close()
        self.bridge = MessagingBridge(self.context)
        fresh_event = Event(self.bot, msg_id=MSG)
        self.assertEqual(await self.deliver(fresh_event), Delivery.UNKNOWN)
        self.assertEqual(len(self.session.posts), 1)

    async def test_terminal_rejections_and_uncertain_delivery_never_retry(self):
        for i, (response, expected) in enumerate(
            (
                ((400, {"code": 40034005}), Delivery.EXPIRED),
                ((400, {"code": 40034128}), Delivery.EXHAUSTED),
                (ConnectionResetError(), Delivery.UNKNOWN),
                (TimeoutError(), Delivery.UNKNOWN),
                ((500, {"code": 40054004}), Delivery.UNKNOWN),
                ((503, {"id": "fixture-sent"}), Delivery.UNKNOWN),
                ((409, {"message": "duplicate sequence"}), Delivery.UNKNOWN),
                ((307, {}), Delivery.UNKNOWN),
                ((204, None), Delivery.UNKNOWN),
                ((200, {}), Delivery.UNKNOWN),
                ((200, {"id": " "}), Delivery.UNKNOWN),
            )
        ):
            with self.subTest(response=response):
                event = Event(self.bot, msg_id=f"source-{i}")
                self.session.responses.append(response)
                self.assertEqual(await self.deliver(event), expected)
                self.assertEqual(await self.deliver(event), Delivery.UNKNOWN)
                self.assertEqual(len(self.session.posts), i + 1)
                self.assert_post(-1, USER_PATH, self.expected_card(msg=f"source-{i}"))

    async def test_failed_guidance_stops_after_one_group_post(self):
        for i, (response, outcome) in enumerate(
            (
                (ConnectionResetError(), Delivery.UNKNOWN),
                ((400, {"code": 40034128}), Delivery.EXHAUSTED),
                ((400, {"code": 40034005}), Delivery.EXPIRED),
            )
        ):
            event = Event(self.bot, msg_id=f"guidance-{i}")
            self.session.responses.extend(((403, {"code": 40054004}), response))
            self.assertEqual(await self.deliver(event), outcome)
            self.assertEqual(await self.deliver(event), Delivery.UNKNOWN)
            self.assertEqual(len(self.session.posts), 2)
            self.assert_post(
                1,
                GROUP_PATH,
                {
                    "msg_id": f"guidance-{i}",
                    "msg_seq": 10002,
                    "msg_type": 0,
                    "content": PRIVATE_HINT,
                },
            )
            self.session.posts.clear()


if __name__ == "__main__":
    unittest.main()
