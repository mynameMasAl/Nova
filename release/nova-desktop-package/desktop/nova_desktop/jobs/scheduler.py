"""APScheduler jobs (heartbeat, Gmail polling, deadline alerts, job queue worker, cleanup)."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from ..agent.loop import NovaAgentLoop
from ..config import NovaSettings
from ..db.repositories import NovaRepository
from ..tools.base import ToolRegistry
from ..tools.gmail_tool import load_google_credentials

logger = logging.getLogger(__name__)


class NovaJobRunner:
    """Executes queued background jobs (research, files_organize, script) sequentially."""

    def __init__(
        self,
        *,
        repo: NovaRepository,
        agent_loop: NovaAgentLoop,
        tools: ToolRegistry,
        on_job_updated: Optional[Callable[[dict[str, Any]], None]] = None,
    ) -> None:
        self.repo = repo
        self.agent_loop = agent_loop
        self.tools = tools
        self.on_job_updated = on_job_updated
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._worker_task: Optional[asyncio.Task[None]] = None

    def start(self) -> None:
        if self._worker_task is None or self._worker_task.done():
            self._worker_task = asyncio.create_task(self._run_worker())

    async def stop(self) -> None:
        if self._worker_task is not None:
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass
            self._worker_task = None

    async def enqueue(self, job_id: str) -> None:
        await self._queue.put(job_id)

    async def _run_worker(self) -> None:
        while True:
            job_id = await self._queue.get()
            try:
                await self._process_job(job_id)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.exception("Job %s gagal: %s", job_id, exc)
                self.repo.update_job(job_id, status="failed", error=str(exc), progress_label="Gagal")
            finally:
                self._queue.task_done()

    async def _process_job(self, job_id: str) -> None:
        job = self.repo.get_job(job_id)
        if not job:
            return
        self.repo.update_job(job_id, status="running", progress=10, progress_label="Memulai tugas")
        kind = job["kind"]
        payload = job.get("input") or {}
        uid = job["user_id"]

        if kind == "research":
            topic = str(payload.get("topic") or payload.get("query") or "")
            tool = self.tools.get("research_search")
            if tool is not None:
                def _prog(pct: int, label: str) -> None:
                    self.repo.update_job(job_id, progress=pct, progress_label=label)

                res = await tool.execute({"topic": topic}, user_id=uid)  # type: ignore[call-arg]
                summary = await self.agent_loop.run(
                    f"Ringkas hasil riset singkat untuk topik '{topic}': {res.get('content', '')[:2500]}",
                    user_id=uid,
                )
                self.repo.update_job(
                    job_id,
                    status="done",
                    progress=100,
                    progress_label="Selesai",
                    result={"report": summary.reply, "raw": res},
                )
                self.repo.add_notification(title=f"Riset selesai: {topic}", body=summary.reply[:180])
                return

        if kind in ("files_organize", "script"):
            # Sensitive operations always go through the agent approval gate.
            prompt = str(payload.get("prompt") or f"Jalankan tugas {kind} dengan input: {payload}")
            res = await self.agent_loop.run(prompt, user_id=uid)
            self.repo.update_job(
                job_id,
                status="done",
                progress=100,
                progress_label="Menunggu persetujuan" if res.pending_approvals else "Selesai",
                result={"reply": res.reply, "pending_approvals": res.pending_approvals},
            )
            return

        # Generic command execution
        res = await self.agent_loop.run(str(payload.get("text") or payload), user_id=uid)
        self.repo.update_job(
            job_id,
            status="done",
            progress=100,
            progress_label="Selesai",
            result={"reply": res.reply},
        )


class NovaScheduler:
    """Schedules periodic desktop polling, reminders, and cleanup tasks."""

    def __init__(
        self,
        *,
        repo: NovaRepository,
        tools: ToolRegistry,
        settings: NovaSettings,
    ) -> None:
        self.repo = repo
        self.tools = tools
        self.settings = settings
        self.scheduler = AsyncIOScheduler()
        self._reminded_keys: set[str] = set()

    def start(self) -> None:
        if self.scheduler.running:
            return
        self.scheduler.add_job(self._tick_supabase, "interval", seconds=15, id="supabase_tick", replace_existing=True)
        self.scheduler.add_job(self._poll_gmail, "interval", minutes=3, id="gmail_poll", replace_existing=True)
        self.scheduler.add_job(self._check_deadlines, "interval", minutes=5, id="deadline_reminders", replace_existing=True)
        self.scheduler.add_job(self._expire_and_prune, "interval", minutes=10, id="housekeeping", replace_existing=True)
        self.scheduler.add_job(self._daily_briefing, "cron", hour=7, minute=0, id="daily_briefing", replace_existing=True)
        self.scheduler.start()

    def stop(self) -> None:
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)

    async def _tick_supabase(self) -> None:
        if self.repo.session_mgr.is_signed_in:
            self.repo.sync_user_token()
            await asyncio.to_thread(self.repo.supabase.desktop_tick)

    async def _poll_gmail(self) -> None:
        if load_google_credentials(self.settings) is None:
            return
        tool = self.tools.get("gmail_list")
        if tool is None:
            return
        try:
            res = await tool.execute({"max_results": 5}, user_id=self.repo.active_user_id)
            for em in res.get("emails") or []:
                self.repo.add_summary("gmail", f"{em['subject']}: {em['summary']}")
        except Exception as exc:
            logger.debug("Polling Gmail gagal: %s", exc)

    async def _check_deadlines(self) -> None:
        now = datetime.now(timezone.utc)
        for task in self.repo.list_tasks():
            if task.get("status") in ("selesai", "diabaikan") or not task.get("deadline"):
                continue
            try:
                due = datetime.fromisoformat(str(task["deadline"]).replace("Z", "+00:00"))
            except ValueError:
                continue
            diff_min = (due - now).total_seconds() / 60.0
            for threshold, label in ((1440, "1 hari lagi"), (360, "6 jam lagi"), (120, "2 jam lagi"), (30, "30 menit lagi")):
                key = f"{task['id']}:{threshold}"
                if 0 < diff_min <= threshold and key not in self._reminded_keys:
                    self._reminded_keys.add(key)
                    urgent = threshold <= 120
                    self.repo.add_notification(
                        title=f"Tenggat dekat ({label}): {task['title']}",
                        body="Bro, tinggal sebentar lagi — yuk bereskan sekarang." if urgent else f"Jadwal {task['title']} {label}.",
                        level="urgent" if urgent else "normal",
                    )
                    break

    async def _expire_and_prune(self) -> None:
        self.repo.local.expire_stale_approvals()
        self.repo.local.prune_old_summaries(days=30)

    async def _daily_briefing(self) -> None:
        tool = self.tools.get("news_briefing")
        if tool is not None:
            try:
                await tool.execute({"topic": "teknologi", "limit": 5}, user_id=self.repo.active_user_id)
            except Exception as exc:
                logger.debug("Briefing harian gagal: %s", exc)
