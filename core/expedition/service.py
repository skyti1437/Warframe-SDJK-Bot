"""One computation path for chat and AstrBot plugin views."""

import asyncio
from collections.abc import Awaitable, Callable

from .catalog import Catalog, Invalid
from .chat import command
from .diagnostics import report
from .feeds import Feeds
from .planner import plan


class Busy(Exception):
    pass


class Expedition:
    def __init__(
        self,
        catalog: Catalog,
        config,
        reader,
        diagnostics: Callable[[], Awaitable[list]] | None = None,
    ):
        self.catalog = catalog
        self.config = config
        self.feeds = Feeds(catalog, config, reader)
        self.diagnostics = diagnostics
        self.lock = asyncio.Lock()
        self.jobs = set()
        self.closed = False

    async def _cpu(self, fn, *args):
        # A disconnected view cannot leave an unbounded number of workers
        # running. Keep the lock until the actual thread has finished.
        if self.closed or len(self.jobs) >= 4:
            raise Busy

        async def work():
            async with self.lock:
                if self.closed:
                    raise Busy
                return await asyncio.to_thread(fn, *args)

        job = asyncio.create_task(work())
        self.jobs.add(job)

        def finished(task):
            self.jobs.discard(task)
            if not task.cancelled():
                task.exception()

        job.add_done_callback(finished)
        value = await asyncio.shield(job)
        if self.closed:
            raise Busy
        return value

    async def compute(self, options):
        return await self._cpu(plan, self.catalog, options)

    async def query(self, action, body=None):
        if self.closed:
            raise Busy
        if action == "catalog":
            return {
                **self.catalog.summary(),
                "features": {kind: self.feeds.enabled(kind) for kind in ("world", "market")},
            }
        if action == "health":
            host = await self.diagnostics() if self.diagnostics else []
            return report(self.catalog, self.feeds, host)
        if action == "detail":
            if not isinstance(body, dict) or set(body) != {"target"}:
                raise Invalid("请选择目标。")
            return self.catalog.detail(body["target"])
        if action == "plan" or action == "card":
            options = self.catalog.parse(body)
            result = await self.compute(options)
            if action == "card":
                if not result["route"]:
                    raise Invalid("暂无可用路线。")
                return options, result
            return {**result, "command": command(options)}
        if not isinstance(body, dict) or not isinstance(body.get("target"), str):
            raise Invalid("请选择目标。")
        item = self.catalog.items.get(body["target"])
        if item is not None and action == "world" and set(body) == {"target", "relic"}:
            label = body["relic"]
            if isinstance(label, str) and label in item["relics"]:
                return await self.feeds.fissures(label)
        if item is not None and action == "market" and set(body) == {"target", "part"}:
            part = body["part"]
            if type(part) is int and 0 <= part < len(item["parts"]):
                return await self.feeds.price(body["target"], part)
        raise Invalid("请重新选择遗物或部件。")

    async def close(self):
        self.closed = True
        await self.feeds.close()
        await asyncio.gather(*self.jobs, return_exceptions=True)
