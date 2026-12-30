"""离线替身只作用于取数模块本身，不修改进程的单调时钟或事件循环。"""

from contextlib import ExitStack, contextmanager
from unittest.mock import patch

from core import api_client
from core.sources import auctions, catalog, http, market, market_search, rankings, riven_reports


@contextmanager
def market_clock(clock, loop=None):
    with ExitStack() as scope:
        for source in (api_client, market, http, auctions, rankings, riven_reports):
            if hasattr(source, "time"):
                scope.enter_context(patch.object(source, "time", clock))
            if loop is not None and hasattr(source, "asyncio"):
                scope.enter_context(patch.object(source, "asyncio", loop))
        yield


@contextmanager
def market_data(folder):
    with ExitStack() as scope:
        for source in (catalog, market, market_search, rankings):
            scope.enter_context(patch.object(source, "DATA_DIR", folder))
        yield
