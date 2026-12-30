"""识图提示词与临时对比。"""

from __future__ import annotations

import asyncio
import hashlib
import uuid

from .operations import _panel_diagnostic, _panel_error
from .runtime import (
    MAX_PROMPT_LENGTH,
    PromptConflict,
    TASKS,
    original_vision_prompt,
    prepare_image,
    preset_catalog,
    preset_detail,
    run_comparison,
)
from .vision import _VISION_CALL_AUDIT


_COMPARE_TTL = 600


class ComparisonRoutes:
    # ---- 设置 ----
    def _provider_ids(self) -> list[str]:
        try:
            provs = self.p.context.get_all_providers() or []
        except Exception:  # noqa: BLE001
            return []
        return sorted({self._pid(p) for p in provs} - {"?"})

    async def vision_prompt_presets(self):
        if (g := self._gone()) is not None:
            return {**g, "ok": False, "attempted": 0, "actual_http_requests": 0}
        preset_id, task = self._query("preset_id"), self._query("task")
        if not preset_id and not task:
            return {"ok": True, "presets": preset_catalog()}
        try:
            return {"ok": True, **preset_detail(preset_id, task)}
        except ValueError:
            return _panel_error(
                "vision.invalid_preset", "请选择有效方案与任务", status=None, ok=False
            )

    @staticmethod
    def _compare_error(code, message, *, entered=False, **extra):
        return {
            "ok": False,
            "code": code,
            "message_key": f"error.comparison.{code}",
            "params": {},
            "message": message,
            "attempted": None if entered else 0,
            "sent": None if entered else False,
            "attempted_unit": "provider_text_chat_call",
            "sent_semantics": "provider_method_invoked",
            "actual_http_requests": None if entered else 0,
            **extra,
        }

    @staticmethod
    def _cancel_compare_expiry(job):
        handle = job.pop("expiry_handle", None)
        if handle is not None:
            handle.cancel()

    def _expire_compare(self, token):
        job = self._compare_jobs.get(token)
        if job is not None and job["state"] == "ready":
            self._drop_compare_snapshot(token, job)

    def _compare_prune(self):
        now = self._monotonic()
        for token, job in list(self._compare_jobs.items()):
            if job["state"] == "ready" and job["expires"] <= now:
                self._drop_compare_snapshot(token, job)
        for token, job in list(self._compare_results.items()):
            if job["expires"] <= now:
                del self._compare_results[token]

    def _drop_compare_snapshot(self, token, job):
        self._cancel_compare_expiry(job)
        self._compare_jobs.pop(token, None)
        for key in ("prepared", "provider", "original", "candidate"):
            job.pop(key, None)

    def _compare_finish(self, token, job):
        self._drop_compare_snapshot(token, job)
        if not self.closed:
            job["expires"] = self._monotonic() + _COMPARE_TTL
            self._compare_results[token] = job
            while len(self._compare_results) > 32:
                del self._compare_results[next(iter(self._compare_results))]
            self._expire_caches()

    async def vision_compare_status(self):
        """读取待执行、执行中或缓存的终态；查询从不启动任务。"""
        if self.closed:
            return self._compare_error("closed", "面板已关闭")
        token = self._query("token")
        job = self._compare_jobs.get(token) or self._compare_results.get(token)
        if not job or (job["state"] != "running" and job["expires"] <= self._monotonic()):
            return self._compare_error("token_unavailable", "对比任务不存在或已过期")
        result = {
            "ok": True,
            "token": token,
            "state": job["state"],
            "attempted": 0,
            "sent": False,
            **_VISION_CALL_AUDIT,
        }
        if "result" in job:
            result["result"] = {**job["result"], "cached": True}
        return result

    async def vision_compare_release(self):
        """只释放尚未执行的快照；终态缓存避免旧令牌重新发送。"""
        if self.closed:
            return self._compare_error("closed", "面板已关闭")
        body = await self._body()
        if self.closed:
            return self._compare_error("closed", "面板已关闭")
        self._compare_prune()
        token = body.get("token")
        if not isinstance(token, str):
            return self._compare_error("token_unavailable", "对比任务不存在或已过期")
        if token in self._compare_results:
            return {**self._compare_results[token]["result"], "cached": True}
        job = self._compare_jobs.get(token)
        if job is None:
            return self._compare_error("token_unavailable", "对比任务不存在或已过期")
        if job["state"] == "running":
            return self._compare_error("busy", "对比正在执行，无法释放")
        job["state"] = "discarded"
        job["result"] = {
            **self._compare_error("discarded", "未执行的对比已释放"),
            "ok": True,
            "released": True,
            "token": token,
            "cached": False,
        }
        self._compare_finish(token, job)
        return job["result"]

    async def vision_compare_prepare(self):
        if self.closed:
            return self._compare_error("closed", "面板已关闭")
        result = await self._vision_compare_prepare()
        if self.closed:
            return self._compare_error("closed", "面板已关闭")
        if not result.get("ok"):
            return self._compare_error(
                result.get("code", "invalid_prepare"),
                result.get("message", "无法准备对比"),
                **{
                    k: v
                    for k, v in result.items()
                    if k
                    not in ("ok", "code", "message", "attempted", "sent", "actual_http_requests")
                },
            )
        return result

    async def _vision_compare_prepare(self):
        """仅冻结本次图片和指令；不保存方案、不发送模型。"""
        if (g := self._gone()) is not None:
            return {**g, "ok": False, "attempted": 0, "actual_http_requests": 0}
        self._compare_prune()
        if len(self._compare_preparing) + len(self._compare_jobs) >= 4:
            return self._compare_error(
                "prepare_capacity", "最多保留四个待执行对比，请执行或释放后再准备"
            )
        token = uuid.uuid4().hex
        self._compare_preparing[token] = None
        try:
            return await self._prepare_compare_snapshot(token)
        finally:
            worker = self._compare_preparing.get(token)
            if worker is None or worker.done():
                self._compare_preparing.pop(token, None)
            else:
                # 请求取消只结束等待；直到图片线程退出，该请求仍占一个名额。
                def release(future):
                    if not future.cancelled():
                        future.exception()
                    self._compare_preparing.pop(token, None)

                worker.add_done_callback(release)

    async def _prepare_compare_snapshot(self, token):
        body = await self._body()
        if self.closed:
            return self._compare_error("closed", "面板已关闭")
        task, pid = body.get("task"), body.get("provider_id")
        if not isinstance(task, str) or task not in TASKS or not isinstance(pid, str):
            return _panel_error(
                "comparison.invalid_selection", "请选择识别任务和已加载渠道", status=None, ok=False
            )
        try:
            provs = [p for p in self.p.context.get_all_providers() if self._pid(p) == pid]
        except Exception:
            provs = []
        if len(provs) != 1 or pid == "?":
            return _panel_error(
                "comparison.provider_unavailable",
                "渠道未加载或 ID 不唯一，请刷新",
                status=None,
                ok=False,
            )
        source = body.get("candidate_source", "draft")
        try:
            revision = None
            preset_id = None
            if source == "draft":
                view = self.p.vision_prompts.view(pid, task)
                revision = body.get("revision")
                if type(revision) is not int or revision != view["revision"]:
                    return _panel_error(
                        "revision_conflict",
                        "草稿版本已变化，请重新读取",
                        status=None,
                        message_key="error.comparison.revision_conflict",
                        ok=False,
                    )
                candidate = view["draft"]
                if not candidate:
                    return _panel_error(
                        "comparison.empty_draft", "请先保存非空草稿", status=None, ok=False
                    )
            elif source == "preset":
                preset_id = body.get("preset_id")
                candidate = preset_detail(preset_id, task)["prompt"]
            else:
                return _panel_error(
                    "comparison.invalid_source",
                    "候选来源应为 draft 或 preset",
                    status=None,
                    ok=False,
                )
            original = original_vision_prompt(task)
            if original == candidate:
                return _panel_error(
                    "comparison.identical_prompts",
                    "两侧提示词相同，请修改草稿或选择有覆盖的方案",
                    status=None,
                    ok=False,
                )
            worker = asyncio.create_task(asyncio.to_thread(prepare_image, body.get("image"), task))
            self._compare_preparing[token] = worker
            prepared = await asyncio.shield(worker)
        except (ValueError, OSError):
            return _panel_error(
                "comparison.invalid_input",
                "草稿、固定方案或图片无效，请检查格式和大小",
                status=None,
                ok=False,
            )
        if (g := self._gone()) is not None:
            return {**g, "ok": False, "attempted": 0, "actual_http_requests": 0}
        info = {
            "ok": True,
            "token": token,
            "expires_in": _COMPARE_TTL,
            "provider_id": pid,
            "task": task,
            "candidate_source": source,
            "preset_id": preset_id,
            "revision": revision,
            "image": {k: v for k, v in prepared.items() if k not in ("image_url", "task")},
            "prompts": {
                "original": {"sha256": hashlib.sha256(original.encode()).hexdigest()},
                "candidate": {"sha256": hashlib.sha256(candidate.encode()).hexdigest()},
            },
            "provider_call_cap": 2,
            "attempted": 0,
            "attempted_unit": "provider_text_chat_call",
            "sent": False,
            "sent_semantics": "provider_method_invoked",
            "actual_http_requests": 0,
            "notice": "执行将把这份图片交给选定渠道，两侧各调用一次；SDK 内部 HTTP 次数与费用未统计。",
        }
        self._compare_jobs[token] = {
            "state": "ready",
            "expires": self._monotonic() + _COMPARE_TTL,
            "expiry_handle": asyncio.get_running_loop().call_later(
                _COMPARE_TTL, self._expire_compare, token
            ),
            "info": info,
            "provider": provs[0],
            "prepared": prepared,
            "original": original,
            "candidate": candidate,
        }
        return info

    async def vision_compare_run(self):
        """同一准备令牌只执行一次；重发返回缓存，取消或失败也不会重放。"""
        if self.closed:
            return self._compare_error("closed", "面板已关闭")
        body = await self._body()
        if self.closed:
            return self._compare_error("closed", "面板已关闭")
        token = body.get("token")
        if body.get("confirm") is not True:
            return self._compare_error(
                "confirmation_required", "请确认图片、渠道和两次调用后再执行"
            )
        self._compare_prune()
        if not isinstance(token, str):
            return self._compare_error("token_unavailable", "对比任务不存在或已过期，请重新准备")
        if token in self._compare_results:
            result = self._compare_results[token]["result"]
            if result.get("released"):
                return self._compare_error(
                    "token_unavailable", "对比已释放，请重新准备", token=token
                )
            return {**result, "cached": True}
        job = self._compare_jobs.get(token)
        if job is None:
            return self._compare_error("token_unavailable", "对比任务不存在或已过期，请重新准备")
        if job["state"] == "running" or self._test_lock.locked():
            return self._compare_error("busy", "已有测试正在执行")
        job["state"] = "running"
        self._cancel_compare_expiry(job)
        async with self._test_lock:
            self._compare_task = asyncio.current_task()
            entered = False
            try:
                providers = self.p.context.get_all_providers() or []
                if (
                    sum(p is job["provider"] for p in providers) != 1
                    or self._pid(job["provider"]) != job["info"]["provider_id"]
                ):
                    job["state"] = "failed"
                    job["result"] = self._compare_error(
                        "provider_changed", "准备后渠道实例已变化，请重新准备", token=token
                    )
                else:
                    entered = True
                    result = await run_comparison(
                        job["provider"],
                        job["info"]["task"],
                        job["prepared"],
                        job["original"],
                        job["candidate"],
                        allowed=lambda: not self.closed,
                        reserve_budget=self._reserve_panel_vision_call,
                    )
                    job["result"] = {
                        **result,
                        "token": token,
                        "provider_id": job["info"]["provider_id"],
                        "snapshot": job["info"],
                        "cached": False,
                    }
                    job["state"] = "done"
            except asyncio.CancelledError:
                job["state"] = "cancelled"
                job["result"] = self._compare_error(
                    "cancelled", "对比已取消", entered=entered, token=token
                )
                raise
            except Exception:
                job["state"] = "failed"
                job["result"] = self._compare_error(
                    "comparison_failed", "对比未完成，请重新准备", entered=entered, token=token
                )
            finally:
                self._compare_task = None
                self._compare_finish(token, job)
        return job["result"]

    async def vision_prompts(self):
        """无参数列出任务与渠道；指定渠道、任务时返回内置原文及该渠道的独立状态。"""
        if (g := self._gone()) is not None:
            return g
        provider_id = self._query("provider_id")
        task = self._query("task")
        if not provider_id and not task:
            providers = self._provider_ids()
            store = getattr(self.p, "vision_prompts", None)
            customized, customized_error = None, None
            if store is None:
                customized_error = "已有方案存储尚未就绪，请刷新页面"
            else:
                try:
                    loaded = set(providers)
                    customized = [
                        {**row, "loaded": row["provider_id"] in loaded} for row in store.overview()
                    ]
                except (ValueError, OSError):
                    customized_error = "已有方案读取失败，请检查运行目录中的提示词配置"
            return {
                "status": "ok",
                "providers": providers,
                "tasks": [{"id": key, **info} for key, info in TASKS.items()],
                "max_prompt_length": MAX_PROMPT_LENGTH,
                "customized": customized,
                "customized_error": customized_error,
            }
        if task not in TASKS or not provider_id:
            return _panel_error("vision.invalid_prompt_selection", "请选择渠道和识别任务")
        try:
            view = self.p.vision_prompts.view(provider_id, task)
        except ValueError as exc:
            return _panel_error(
                "vision.invalid_prompt_config", str(exc), diagnostic=_panel_diagnostic(exc)
            )
        except OSError:
            return _panel_error("vision.prompt_read_failed", "提示词文件读取失败，请检查运行目录")
        return {
            "status": "ok",
            "provider_id": provider_id,
            "task": task,
            "original": original_vision_prompt(task),
            "loaded": provider_id in self._provider_ids(),
            **view,
        }

    async def vision_prompt_update(self):
        """只改指定渠道和任务；草稿、启用、恢复分开，任何操作都不调用模型。"""
        if (g := self._gone()) is not None:
            return g
        body = await self._body()
        if (g := self._gone()) is not None:
            return g
        provider_id, task, action = body.get("provider_id"), body.get("task"), body.get("action")
        if not isinstance(task, str) or task not in TASKS:
            return _panel_error("vision.invalid_task", "请选择有效的识别任务")
        if action in ("save", "activate") and provider_id not in self._provider_ids():
            return _panel_error("vision.provider_unloaded", "渠道未加载，请刷新渠道列表")
        try:
            view = self.p.vision_prompts.apply(
                provider_id, task, action, body.get("revision"), text=body.get("text")
            )
        except PromptConflict as exc:
            return _panel_error(
                "revision_conflict", str(exc), message_key="error.vision.revision_conflict"
            )
        except ValueError as exc:
            return _panel_error(
                "vision.invalid_prompt_update", str(exc), diagnostic=_panel_diagnostic(exc)
            )
        except OSError:
            return _panel_error("vision.prompt_write_failed", "提示词文件保存失败，请检查运行目录")
        return {"status": "ok", "provider_id": provider_id, "task": task, **view}
