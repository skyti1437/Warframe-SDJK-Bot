"""受限上传和后台文件操作。"""

from __future__ import annotations

import asyncio
import inspect


class UploadRoutes:
    @staticmethod
    async def _upload_file():
        try:
            from astrbot.api.web import request

            files = await request.files()
        except ImportError:  # 旧版 AstrBot：Quart 风格
            from quart import request

            files = await request.files
        return files.get("file") if files else None

    @staticmethod
    async def _upload_thread(fn, *args):
        worker = asyncio.create_task(asyncio.to_thread(fn, *args))
        try:
            return await asyncio.shield(worker)
        except asyncio.CancelledError:
            # 同步读取和图片解码一旦开工，文件及容量名额要等线程退出才能释放。
            cleanup = asyncio.gather(worker, return_exceptions=True)
            while not cleanup.done():
                try:
                    await asyncio.shield(cleanup)
                except asyncio.CancelledError:
                    continue
            result = cleanup.result()[0]
            if inspect.iscoroutine(result):
                result.close()
            raise

    async def _read_upload(self, up, size: int) -> bytes:
        read = up.read
        if inspect.iscoroutinefunction(read):
            return await read(size)
        chunk = await self._upload_thread(read, size)
        return await chunk if inspect.isawaitable(chunk) else chunk
