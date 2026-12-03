"""QQ素材真实入口契约：不联网，不接触真实账号。"""

import asyncio
import hashlib
import json
import sys
import tempfile
import unittest

import httpx
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.qq_media import QQMaterialError, QQMaterialStore, _https


class HeaderOnlyStream(httpx.AsyncByteStream):
    def __init__(self):
        self.reads = 0
        self.closed = False

    def __aiter__(self):
        self.reads += 1
        raise AssertionError("COS 上传回复不应读取正文")

    async def aclose(self):
        self.closed = True


def expire_put_at(stage):
    from core import qq_media

    async def wait(tasks, *, timeout):
        assert 0 < timeout <= qq_media._COS_TIMEOUT_S
        await asyncio.wait_for(stage.wait(), 10)
        assert all(not task.done() for task in tasks)
        return set(), tasks

    return patch.object(qq_media, "asyncio", SimpleNamespace(**(vars(asyncio) | {"wait": wait})))


class Materials(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.image = self.root / "wrong-extension.txt"
        im = Image.new("RGB", (7, 11), "red")
        im.save(self.image, format="PNG")
        self.store = QQMaterialStore(self.root, ttl=300)
        self.serial = 0
        self.calls = []

        async def request(api, method, path, **kwargs):
            self.calls.append((api, method, path, kwargs))
            if path.endswith("prepare"):
                return {
                    "upload_id": "u",
                    "presigned_url": "https://bucket.cos.ap-shanghai.myqcloud.com/a?signature=private",
                }
            if path.endswith("complete"):
                self.serial += 1
                return {
                    "image_id": str(self.serial),
                    "url": "qqbot-media://image/v1/token",
                    "ttl": 300,
                }
            return {}

        self.store._request = request
        self.status = 200
        self.headers = {"etag": hashlib.md5(self.image.read_bytes()).hexdigest()}
        self.streams = []
        self.puts = []
        self.before_headers = None
        self.stream_factory = HeaderOnlyStream

        async def respond(request):
            self.puts.append(request)
            if self.before_headers:
                await self.before_headers()
            stream = self.stream_factory()
            self.streams.append(stream)
            return httpx.Response(self.status, headers=self.headers, stream=stream)

        client = httpx.AsyncClient
        self.patch = patch(
            "core.qq_media.httpx.AsyncClient",
            side_effect=lambda **kwargs: client(transport=httpx.MockTransport(respond), **kwargs),
        )
        self.factory = self.patch.start()

    async def asyncTearDown(self):
        await self.store.close()
        self.patch.stop()
        self.tmp.cleanup()
        self.assertTrue(all(stream.reads == 0 and stream.closed for stream in self.streams))

    async def test_account_and_concurrent_dedup(self):
        leases = await asyncio.gather(
            *(self.store.get("a", object(), str(self.image)) for _ in range(8))
        )
        self.assertEqual(self.serial, 1)
        self.assertEqual((leases[0].ref.width, leases[0].ref.height), (7, 11))
        other = await self.store.get("b", object(), str(self.image))
        self.assertNotEqual(other.ref.image_id, leases[0].ref.image_id)
        for lease in leases + [other]:
            await lease.release()
        prepare = [call for call in self.calls if call[2].endswith("prepare")][0][3]["json"]
        self.assertTrue(prepare["file_name"].endswith(".png"))
        self.assertEqual(prepare["content_type"], "image/png")

    async def test_slow_upload_bounds_read_images(self):
        from core import qq_media

        started, release = asyncio.Event(), asyncio.Event()
        upload = self.store._upload

        async def slow(*args):
            started.set()
            await release.wait()
            return await upload(*args)

        loop = asyncio.get_running_loop()
        reads_full, busy = asyncio.Event(), asyncio.Event()
        read_count = busy_count = 0
        image = qq_media._image

        def counted_read():
            nonlocal read_count
            read_count += 1
            if read_count == self.store.READ_SLOTS:
                reads_full.set()

        def observe_image(*args):
            loop.call_soon_threadsafe(counted_read)
            return image(*args)

        async def get():
            nonlocal busy_count
            try:
                return await self.store.get("a", object(), self.image)
            except qq_media.QQMaterialBusy:
                busy_count += 1
                if busy_count == 8 - self.store.READ_SLOTS:
                    busy.set()
                raise

        with patch.object(qq_media, "_image", side_effect=observe_image) as read:
            with patch.object(self.store, "_upload", side_effect=slow):
                tasks = [asyncio.create_task(get()) for _ in range(8)]
                try:
                    await asyncio.wait_for(
                        asyncio.gather(started.wait(), reads_full.wait(), busy.wait()), 10
                    )
                    done = [task for task in tasks if task.done()]
                    pending = [task for task in tasks if not task.done()]
                    # 上传尚未结束，所有已读图都仍由上传或等待上传锁的协程持有。
                    self.assertEqual(read.call_count, self.store.READ_SLOTS)
                    self.assertEqual(len(pending), self.store.READ_SLOTS)
                    self.assertTrue(
                        all(isinstance(t.exception(), qq_media.QQMaterialBusy) for t in done)
                    )
                finally:
                    release.set()
                    results = await asyncio.gather(*tasks, return_exceptions=True)
        leases = [r for r in results if isinstance(r, qq_media.QQMaterialLease)]
        self.assertEqual(len(leases), self.store.READ_SLOTS)
        self.assertEqual(self.serial, 1)
        for lease in leases:
            await lease.release()

    async def test_cos_isolated_and_no_url_persistence(self):
        lease = await self.store.get("a", object(), str(self.image))
        self.factory.assert_called_once_with(timeout=20, follow_redirects=False, trust_env=False)
        self.assertEqual(self.puts[0].method, "PUT")
        self.assertEqual(self.puts[0].headers["content-type"], "image/png")
        ledger = self.store._path.read_text()
        self.assertNotIn("signature", ledger)
        self.assertNotIn("qqbot-media://", ledger)
        await lease.release()

    async def test_pinned_expiration_and_owned_delete(self):
        lease = await self.store.get("a", object(), str(self.image))
        await self.store.invalidate("a", lease.ref)
        await self.store._sweep()
        self.assertFalse(any(c[1] == "DELETE" for c in self.calls))
        await lease.release()
        await self.store._sweep()
        self.assertEqual(
            [c[2] for c in self.calls if c[1] == "DELETE"], ["/v2/media-images/1/delete"]
        )

    async def test_restart_recovers_ownership(self):
        lease = await self.store.get("a", object(), str(self.image))
        await self.store.invalidate("a", lease.ref)
        await lease.release()
        await self.store.close()
        recovered = QQMaterialStore(self.root)
        recovered._request = self.store._request
        recovered.register_account("a", object())
        await recovered._sweep()
        await recovered.close()
        self.assertEqual(json.loads(recovered._path.read_text())["items"], [])

    async def test_invalid_document_preserved_and_plain_image_delivered(self):
        from types import SimpleNamespace
        from test_message_output import (
            Action,
            Event,
            NumericConfigTests,
            Reply,
            body_parts,
            consume,
            parse,
        )

        data_dir = self.root / "plugin_data"
        ledger = data_dir / "qq_media" / self.store._path.name
        ledger.parent.mkdir(parents=True)
        for bad in ("[]", "null", "{}", '{"items":null}', "{broken"):
            with self.subTest(document=bad):
                ledger.write_text(bad)
                with patch("core.qq_media.logger.warning") as warning:
                    plugin = NumericConfigTests().initialize({}, data_dir)
                warning.assert_called_once()
                media = plugin._messaging._qq_media
                try:
                    with self.assertRaises(QQMaterialError):
                        await media.get("test-account", object(), self.image)
                    event = Event()
                    event.bot.api._http = SimpleNamespace(
                        _token=SimpleNamespace(app_id="fixture-app")
                    )
                    from test_message_output import GroupMessage, C2CMessage

                    plugin._messaging._sdk = lambda name: (
                        SimpleNamespace(GroupMessage=GroupMessage, C2CMessage=C2CMessage)
                        if name == "botpy.message"
                        else None
                    )
                    plugin._render_card = AsyncMock(return_value=str(self.image))
                    plugin._schedule_card_cleanup = lambda *args, **kwargs: None
                    reply = Reply("标题", ["正文"], actions=[Action("执行", "仲裁")])
                    results = await consume(
                        plugin, event, plugin._build_results(event, reply, parse("仲裁 -t"))
                    )
                    self.assertEqual(body_parts(results).count(str(self.image)), 1)
                    self.assertIsNone(media._task)
                finally:
                    await plugin._messaging.close()
                self.assertEqual(ledger.read_text(), bad)

    async def test_invalid_rows_isolated_between_owned_records(self):
        first = await self.store.get("a", object(), self.image)
        second = await self.store.get("b", object(), self.image)
        await first.release()
        await second.release()
        rows = list(self.store._records.values())
        for row in rows:
            row["expires"] = 0
        await self.store.close()
        bad = [
            None,
            [],
            {"owner": 42},
            {**rows[0], "account": []},
            {**rows[0], "expires": "yesterday"},
            {**rows[0], "attempts": []},
        ]
        self.store._path.write_text(json.dumps({"items": [rows[0], *bad, rows[1]]}))
        with patch("core.qq_media.logger.warning") as warning:
            restored = QQMaterialStore(self.root)
        self.assertEqual(warning.call_count, len(bad))
        self.assertEqual(list(restored._records.values()), rows)
        restored._request = self.store._request
        restored.register_account("a", object())
        restored.register_account("b", object())
        await restored._sweep()
        await restored.close()
        self.assertEqual(
            {c[2] for c in self.calls if c[1] == "DELETE"},
            {f"/v2/media-images/{row['image_id']}/delete" for row in rows},
        )

    async def test_bad_etag_and_unsupported_image_fail(self):
        self.headers = {"etag": "wrong"}
        with self.assertRaises(QQMaterialError):
            await self.store.get("a", object(), str(self.image))
        self.assertFalse(any(c[2].endswith("complete") for c in self.calls))
        self.image.write_bytes(b"not an image")
        with self.assertRaises(QQMaterialError):
            await self.store.get("a", object(), str(self.image))

    async def test_response_headers_only(self):
        for index, (status, length, success) in enumerate(
            (
                (200, None, True),
                (201, "003", True),
                (204, "0", True),
                (200, "65536", True),
                (200, "65537", False),
                (200, "-1", False),
                (200, "+1", False),
                (200, "", False),
                (200, "1, 2", False),
                (403, None, False),
                (301, "0", False),
            )
        ):
            with self.subTest(status=status, length=length):
                self.status = status
                self.headers.pop("content-length", None)
                if length is not None:
                    self.headers["content-length"] = length
                completed = self.serial
                if success:
                    lease = await self.store.get(str(index), object(), self.image)
                    await lease.release()
                else:
                    with self.assertRaises(QQMaterialError):
                        await self.store.get(str(index), object(), self.image)
                self.assertEqual(self.serial, completed + success)
                self.assertEqual(self.streams[-1].reads, 0)
                self.assertTrue(self.streams[-1].closed)

    async def test_slow_headers_timeout_and_cancel_release_lock(self):
        for cancel in (True, False):
            entered = asyncio.Event()

            async def wait():
                entered.set()
                await asyncio.Future()

            self.before_headers = wait
            deadline = asyncio.Event() if cancel else entered
            with expire_put_at(deadline):
                task = asyncio.create_task(self.store.get("retry", object(), self.image))
                await asyncio.wait_for(entered.wait(), 1)
                if cancel:
                    task.cancel()
                with self.assertRaises(asyncio.CancelledError if cancel else QQMaterialError):
                    await asyncio.wait_for(task, 1)
            self.assertFalse(self.store._lock.locked())
            self.assertFalse(self.store._records)
            self.assertEqual(self.serial, 0)
        self.before_headers = None
        lease = await self.store.get("retry", object(), self.image)
        await lease.release()
        self.assertEqual(self.serial, 1)

    async def test_closing_uses_the_remaining_put_deadline(self):
        from core import qq_media

        now = 0
        started = asyncio.Event()

        class SlowClose(HeaderOnlyStream):
            async def aclose(self):
                nonlocal now
                started.set()
                now += 8
                await super().aclose()

        async def headers():
            nonlocal now
            now += 13

        self.before_headers = headers
        self.stream_factory = SlowClose
        loop_clock = SimpleNamespace(time=lambda: now)
        local = SimpleNamespace(**(vars(asyncio) | {"get_running_loop": lambda: loop_clock}))
        with patch.object(qq_media, "asyncio", local), patch.object(qq_media, "_COS_TIMEOUT_S", 20):
            with self.assertRaises(QQMaterialError):
                await self.store.get("slow-close", object(), self.image)
        self.assertTrue(started.is_set())
        self.assertEqual(self.serial, 0)
        self.assertFalse(self.store._lock.locked())

    async def test_stalled_close_cannot_hold_material_lock_past_deadline(self):
        entered, closing, release = asyncio.Event(), asyncio.Event(), asyncio.Event()

        class StalledClose(HeaderOnlyStream):
            async def aclose(self):
                entered.set()
                try:
                    await asyncio.Future()
                except asyncio.CancelledError:
                    closing.set()
                    await release.wait()
                finally:
                    await super().aclose()

        self.stream_factory = StalledClose
        try:
            with expire_put_at(entered):
                with self.assertRaises(QQMaterialError):
                    await asyncio.wait_for(self.store.get("retry", object(), self.image), 1)
            await asyncio.wait_for(closing.wait(), 1)
            self.assertFalse(self.store._lock.locked())
            self.assertEqual(self.serial, 0)
            self.stream_factory = HeaderOnlyStream
            lease = await self.store.get("retry", object(), self.image)
            await lease.release()
        finally:
            release.set()
            await asyncio.gather(*self.store._cos_puts, return_exceptions=True)
        self.assertEqual(self.serial, 1)

    async def test_quota_fails_without_evicting_pinned(self):
        self.store._max = 1
        lease = await self.store.get("a", object(), str(self.image))
        with self.assertRaises(QQMaterialError):
            await self.store.get("b", object(), str(self.image))
        await lease.release()

    async def test_uncertain_complete_recovers_only_owned_filename(self):
        original = self.store._request

        async def uncertain(api, method, path, **kwargs):
            if path.endswith("complete"):
                raise QQMaterialError("response lost")
            return await original(api, method, path, **kwargs)

        self.store._request = uncertain
        with self.assertRaises(QQMaterialError):
            await self.store.get("a", object(), str(self.image))
        row = next(iter(self.store._records.values()))
        await self.store._sweep()
        self.assertEqual(len(self.store._records), 1)
        self.assertFalse(any(c[1] == "DELETE" for c in self.calls))
        row["expires"] = 0

        async def recovered(api, method, path, **kwargs):
            if method == "GET":
                return {
                    "images": [
                        {"image_id": "foreign", "file_name": "other-plugin.png"},
                        {"image_id": "owned", "file_name": row["filename"]},
                    ]
                }
            return await original(api, method, path, **kwargs)

        self.store._request = recovered
        await self.store._sweep()
        self.assertEqual(
            [c[2] for c in self.calls if c[1] == "DELETE"], ["/v2/media-images/owned/delete"]
        )
        self.assertEqual(self.store._records, {})

    async def test_pending_missing_result_keeps_ownership_until_eventual_creation(self):
        original = self.store._request

        async def uncertain(api, method, path, **kwargs):
            if path.endswith("complete"):
                raise QQMaterialError("response lost")
            return await original(api, method, path, **kwargs)

        self.store._request = uncertain
        with self.assertRaises(QQMaterialError):
            await self.store.get("a", object(), str(self.image))
        owner, row = next(iter(self.store._records.items()))
        self.assertGreater(row["expires"], 0)
        row["expires"] = 0

        async def missing(api, method, path, **kwargs):
            if method == "GET":
                return {"images": [{"file_name": "foreign.png", "image_id": "foreign"}]}
            return await original(api, method, path, **kwargs)

        self.store._request = missing
        await self.store._sweep()
        self.assertIn(owner, self.store._records)
        self.assertGreater(self.store._records[owner]["retry_at"], 0)
        self.assertEqual(self.store._records[owner]["attempts"], 1)
        self.store._records[owner]["retry_at"] = 0

        async def appeared(api, method, path, **kwargs):
            if method == "GET":
                return {
                    "images": [
                        {"file_name": "foreign.png", "image_id": "foreign"},
                        {"file_name": row["filename"], "image_id": "eventual"},
                    ]
                }
            return await original(api, method, path, **kwargs)

        self.store._request = appeared
        await self.store._sweep()
        self.assertNotIn(owner, self.store._records)
        self.assertEqual(
            [c[2] for c in self.calls if c[1] == "DELETE"], ["/v2/media-images/eventual/delete"]
        )

    async def test_failed_delete_preserves_ledger_and_backs_off(self):
        lease = await self.store.get("a", object(), str(self.image))
        await self.store.invalidate("a", lease.ref)
        await lease.release()
        original = self.store._request
        deletes = []

        async def failed(api, method, path, **kwargs):
            if method == "DELETE":
                deletes.append(path)
                raise QQMaterialError("temporary failure")
            return await original(api, method, path, **kwargs)

        self.store._request = failed
        await self.store._sweep()
        await self.store._sweep()
        self.assertEqual(len(deletes), 1)
        self.assertEqual(len(json.loads(self.store._path.read_text())["items"]), 1)

    async def test_pending_follows_cursor_and_preserves_on_loop(self):
        row = {"account": "a", "filename": "owned.png"}
        self.store._apis["a"] = object()
        requests = []

        async def listed(api, method, path, **kwargs):
            requests.append(path)
            if "?" not in path:
                return {"images": [], "next_cursor": "next /+"}
            return {"images": [{"file_name": "owned.png", "image_id": "owned"}]}

        self.store._request = listed
        found = await self.store._find_pending(row)
        self.assertEqual(found["image_id"], "owned")
        self.assertEqual(requests[-1], "/v2/media-images?cursor=next+%2F%2B")

        async def loop(*args, **kwargs):
            return {"images": [], "next_cursor": "same"}

        self.store._request = loop
        with self.assertRaises(QQMaterialError):
            await self.store._find_pending(row)

    async def test_maintenance_survives_one_failure(self):
        calls = []
        done = asyncio.Event()

        async def sweep():
            calls.append(1)
            if len(calls) == 1:
                raise OSError("disk busy")
            done.set()

        self.store._ttl = 0.01
        self.store._sweep = sweep
        self.store.register_account("a", object())
        await asyncio.wait_for(done.wait(), timeout=1)
        self.assertFalse(self.store._task.done())

    async def test_jpeg_uses_actual_format_and_close_protects_pin(self):
        Image.new("RGB", (5, 9), "blue").save(self.image, format="JPEG")
        self.headers = {"etag": hashlib.md5(self.image.read_bytes()).hexdigest()}
        lease = await self.store.get("a", object(), str(self.image))
        prepare = next(c[3]["json"] for c in self.calls if c[2].endswith("prepare"))
        self.assertEqual(prepare["content_type"], "image/jpeg")
        self.assertTrue(prepare["file_name"].endswith(".jpg"))
        await self.store.invalidate("a", lease.ref)
        await self.store.close()
        self.assertGreater(json.loads(self.store._path.read_text())["items"][0]["expires"], 0)
        await lease.release()

    def test_unsafe_urls_rejected(self):
        for url in [
            "http://bucket.myqcloud.com/x",
            "https://evil.test/x",
            "https://user:pass@bucket.myqcloud.com/x",
            "https://bucket.myqcloud.com:444/x",
        ]:
            with self.assertRaises(QQMaterialError):
                _https(url, cos=True)


if __name__ == "__main__":
    unittest.main()
