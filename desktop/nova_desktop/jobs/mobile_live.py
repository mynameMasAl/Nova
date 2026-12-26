"""Owner-scoped phone jobs. Realtime only wakes the worker, never supplies an action."""
import asyncio
from contextlib import suppress
from datetime import datetime, timezone
import logging
import re
import time
from collections import deque

import httpx
from realtime import AsyncRealtimeClient, RealtimePostgresChangesListenEvent as Change

from ..agent.approval import mobile_job

logger = logging.getLogger(__name__)
KIND = "mobile_live_v1"


class MobileWorker:
    def __init__(self, repo, agent):
        self.repo, self.agent = repo, agent
        self.wake = asyncio.Event()
        self.realtime = None
        self.auth = None
        self.next_subscribe = 0.0
        self.job_hints = deque(maxlen=64)
        self._err_streak = 0

    async def subscribe(self, uid, token):
        if self.realtime and self.auth == (uid, token) and self.realtime.is_connected:
            return
        await self.disconnect()
        s = self.repo.settings
        self.realtime = AsyncRealtimeClient(s.supabase_url.rstrip("/") + "/realtime/v1",
                                            s.supabase_publishable_key, auto_reconnect=False)
        await self.realtime.set_auth(token)
        channel = self.realtime.channel("mobile-live-" + uid)
        def inserted(payload):
            row = ((payload or {}).get("data") or {}).get("record") or {}
            if row.get("kind") == KIND and row.get("status") == "queued" and row.get("id"):
                self.job_hints.append((uid, row["id"]))
                self.wake.set()
        channel.on_postgres_changes(Change.Insert, inserted, table="jobs", schema="public", filter="user_id=eq." + uid)
        channel.on_postgres_changes(Change.Update, lambda _: self.wake.set(), table="approvals", schema="public", filter="user_id=eq." + uid)
        await channel.subscribe()
        self.auth = (uid, token)

    async def disconnect(self):
        if self.realtime:
            with suppress(Exception):
                await self.realtime.close()
        self.realtime = self.auth = None
        self.job_hints.clear()

    async def run(self):
        try:
            async with httpx.AsyncClient(timeout=10, http2=True) as client:
                self.client = client
                while True:
                    self.wake.clear()
                    delay = 2
                    try:
                        if self.repo.session_mgr.is_signed_in and self.repo.is_uuid_user():
                            await asyncio.to_thread(self.repo.sync_user_token)
                            uid = self.repo.active_user_id
                            token = self.repo.session_mgr.session["access_token"]
                            pending = await self.tick(uid, token)
                            if time.monotonic() >= self.next_subscribe or not (self.realtime and self.realtime.is_connected):
                                try:
                                    await asyncio.wait_for(self.subscribe(uid, token), 3)
                                    self.next_subscribe = time.monotonic() + 60
                                except Exception as sub_exc:
                                    logger.debug("Realtime MobileWorker fallback polling (%s)", type(sub_exc).__name__)
                                    await self.disconnect()
                                    self.next_subscribe = time.monotonic() + 15
                            rt_ok = bool(self.realtime and self.realtime.is_connected)
                            delay = 0 if self.job_hints else (0.75 if rt_ok else 0.30)
                            self._err_streak = 0
                        else:
                            await self.disconnect()
                            self._err_streak = 0
                    except Exception as exc:
                        self._err_streak = min(self._err_streak + 1, 5)
                        delay = min(10.0, 2.0 * self._err_streak)
                        if self._err_streak == 1 or self._err_streak == 5:
                            logger.warning("Sinkronisasi Nova Live tertunda (%s, retry %.0fs)", type(exc).__name__, delay)
                    with suppress(TimeoutError):
                        await asyncio.wait_for(self.wake.wait(), delay)
        finally:
            await self.disconnect()

    def check_owner(self, uid):
        if not self.repo.session_mgr.is_signed_in or self.repo.active_user_id != uid:
            raise PermissionError("Akun Nova berganti.")

    async def request(self, uid, token, table, params, patch=None):
        self.check_owner(uid)
        s = self.repo.settings
        headers = {"apikey": s.supabase_publishable_key, "Authorization": "Bearer " + token,
                   "Prefer": "return=representation"}
        filters = {"user_id": "eq." + uid, **params}
        if table == "jobs":
            filters["kind"] = "eq." + KIND
        response = await self.client.request("GET" if patch is None else "PATCH",
            s.supabase_url.rstrip("/") + "/rest/v1/" + table,
            params=filters, headers=headers, json=patch)
        response.raise_for_status()
        self.check_owner(uid)
        return response.json()

    async def tick(self, uid, token):
        # Persist progress before network writes. Retrying a result never replays an action.
        key = "live_jobs:" + uid
        progress = self.repo.local.get_pref(key, {})
        for jid, state in list(progress.items()):
            if state.get("active"):
                state.update(active=False, final={"status":"failed", "error":"Laptop terputus saat bekerja. Periksa hasil sebelum mengulang."})
            try:
                if not state.get("final"):
                    await self.resume(uid, token, jid, state)
                await self.publish(uid, token, key, progress, jid)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code in (401, 403, 429) or exc.response.status_code >= 500:
                    raise
                logger.warning("Hasil satu tugas belum tersinkron (%s)", exc.response.status_code)
        hint = self.job_hints.popleft() if self.job_hints else None
        if hint and hint[0] == uid:
            jid = hint[1]
        else:
            rows = await self.request(uid, token, "jobs", {"status":"eq.queued", "order":"created_at.asc",
                                                          "select":"id", "limit":"1"})
            if not rows:
                return bool(progress)
            jid = rows[0]["id"]
        claimed = await self.request(uid, token, "jobs", {"status":"eq.queued", "id":"eq."+jid},
                                     {"status":"running"})
        if not claimed:
            return bool(progress)
        received_at = datetime.now(timezone.utc).isoformat()
        state = progress[jid] = {"active":True}
        self.repo.local.set_pref(key, progress)
        self.wake.set()
        text = (claimed[0].get("input") or {}).get("title")
        marker = mobile_job.set(jid)
        try:
            if not isinstance(text, str) or not 0 < len(text.strip()) <= 600:
                raise ValueError("Invalid instruction")
            self.check_owner(uid)
            # Remove a trailing device designation, preserving locations inside instructions.
            text = re.sub(
                r"(?i)\s+di\s+(?:windows(?:\s+pc)?|laptop|desktop|pc)(?:\s+(?:saya|aku|ku))?(?=[.!?]*$)",
                "",
                text.strip(),
            ).strip()
            # A brand-new explicit command from the user's phone clears any stale emergency-stop flag.
            open_tool = self.agent.tools.get("screen_open") if hasattr(self.agent, "tools") else None
            st = getattr(open_tool, "state", None) or getattr(getattr(open_tool, "controller", None), "state", None)
            if st is not None and hasattr(st, "reset"):
                st.reset()
            if text.lower().rstrip("?.!") in {"cek status laptop", "status laptop", "cek jam laptop", "jam laptop"}:
                state["final"] = {"status":"done", "result":{"reply":datetime.now().strftime("Laptop terhubung. Jam laptop %H.%M.")}}
                turn = None
            else:
                turn = await self.run_interruptible(text, uid, token, jid, st)
            if turn is None:
                state.setdefault("final", {"status": "cancelled", "error": "Diinterupsi dari HP."})
            elif turn.pending_approvals:
                state["pending"] = [a["id"] for a in turn.pending_approvals]
            else:
                failed = any(e.get("status") == "error" for e in turn.tool_events)
                if not turn.tool_events:
                    state["final"] = {"status":"failed", "error":"Belum ada aksi terverifikasi. " + turn.reply[:500]}
                elif failed:
                    state["final"] = {"status":"failed", "error":"Aksi laptop gagal. " + turn.reply[:500]}
                else:
                    state["final"] = {"status":"done", "result":{"reply":turn.reply[:1200]}}
        except Exception:
            state["final"] = {"status":"failed","error":"Perintah gagal diproses di laptop."}
        finally:
            mobile_job.reset(marker)
        state["active"] = False
        if state.get("final", {}).get("result"):
            state["final"]["result"]["received_at"] = received_at
        self.repo.local.set_pref(key, progress)
        await self.publish(uid, token, key, progress, jid)
        return True

    async def run_interruptible(self, text, uid, token, jid, screen_state):
        task = asyncio.create_task(self.agent.run(text, user_id=uid))
        stop_watch = asyncio.Event()

        async def _watch_cancel():
            while not stop_watch.is_set() and not task.done():
                with suppress(TimeoutError):
                    await asyncio.wait_for(stop_watch.wait(), 0.5)
                if stop_watch.is_set() or task.done():
                    return False
                try:
                    cancelled = await self.request(uid, token, "jobs", {
                        "id": "eq." + jid, "status": "eq.cancelled", "select": "id",
                    })
                    if cancelled:
                        return True
                except Exception:
                    continue
            return False

        watcher = asyncio.create_task(_watch_cancel())
        try:
            done, _ = await asyncio.wait({task, watcher}, return_when=asyncio.FIRST_COMPLETED)
            if task in done:
                return await task
            if watcher in done and watcher.result():
                if screen_state is not None:
                    screen_state.trigger_stop()
                return None
            return await task
        finally:
            stop_watch.set()
            for pending in (task, watcher):
                if not pending.done():
                    pending.cancel()
            await asyncio.gather(task, watcher, return_exceptions=True)

    async def resume(self, uid, token, jid, state):
        self.repo.local.expire_stale_approvals()
        replies = []
        for aid in state["pending"]:
            rec = self.repo.get_approval(aid)
            if not rec or rec["user_id"] != uid or rec["payload"].get("mobile_job") != jid:
                state["final"] = {"status":"failed","error":"Persetujuan tidak cocok dengan tugas."}
                return
            if rec["status"] == "pending":
                rows = await self.request(uid, token, "approvals", {"id":"eq."+aid,
                                         "select":"status,payload,action_type"})
                if not rows or rows[0]["status"] == "pending":
                    return
                decision = rows[0]["status"]
                if (rows[0]["payload"] != rec["payload"] or rows[0]["action_type"] != rec["action_type"]
                        or decision not in ("approved","rejected")):
                    state["final"] = {"status":"failed", "error":"Persetujuan berubah atau kedaluwarsa."}
                    return
                rec = self.repo.local.decide_approval(aid, decision)
                if rec["status"] == "approved" and not rec.get("_conflict"):
                    self.check_owner(uid)
                    try:
                        await self.agent.execute_approved_action(aid)
                    except Exception:
                        state["final"] = {"status":"failed", "error":"Aksi tidak dapat diselesaikan."}
                        return
            if rec["status"] in ("expired","rejected"):
                state["final"] = {"status":"cancelled","error":"Izin kedaluwarsa." if rec["status"] == "expired" else "Aksi ditolak."}
                return
            outcome = self.repo.local.get_pref("mobile_result:" + aid)
            if not outcome:
                # An approval on the laptop can already be executing in the UI thread.
                if datetime.fromisoformat(rec["expires_at"]) <= datetime.now(timezone.utc):
                    state["final"] = {"status":"failed", "error":"Hasil aksi belum dikonfirmasi laptop."}
                return
            if not outcome["ok"]:
                state["final"] = {"status":"failed","error":outcome["reply"]}
                return
            replies.append(outcome["reply"])
        state["final"] = {"status":"done","result":{"reply":" ".join(replies)[:1200]}}

    async def publish(self, uid, token, key, progress, jid):
        state = progress[jid]
        self.repo.local.set_pref(key, progress)
        if "final" in state:
            patch = {"result":None, **state["final"],"finished_at":datetime.now(timezone.utc).isoformat()}
        else:
            card = None
            for aid in state["pending"]:
                rec = self.repo.get_approval(aid)
                if rec and rec["status"] == "pending":
                    card = {"id":aid, "summary":rec["payload"]["summary"]}
                    break
            if state.get("sent") and state.get("card") == card:
                return
            patch = {"result":{"approval":card}}
        await self.request(uid, token, "jobs", {"id":"eq."+jid, "status":"eq.running"}, patch)
        if "final" in state:
            del progress[jid]
            for aid in state.get("pending", []):
                self.repo.local.set_pref("mobile_result:" + aid, None)
        else:
            state.update(sent=True, card=card)
        self.repo.local.set_pref(key, progress)
