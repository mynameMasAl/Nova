"""FastAPI REST & WebSocket API matching Design System Section 1b and Section 16."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from typing import Any, Optional

from fastapi import Depends, FastAPI, File, Header, HTTPException, Request, Response, UploadFile, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..agent.approval import ApprovalGate
from ..agent.llm import LLMRouter
from ..agent.loop import NovaAgentLoop
from ..auth import AuthenticatedUser, require_auth, verify_websocket_auth
from ..config import NovaSettings, get_settings
from ..db.repositories import NovaRepository
from ..jobs.scheduler import NovaJobRunner, NovaScheduler
from ..jobs.mobile_live import MobileWorker
from ..speech.stt import STTEngine
from ..speech.tts import TTSEngine
from ..system.awake import KeepAwakeController
from ..system.desktop_controller import DesktopController, ScreenControllerState, is_uac_prompt_active
from ..system.permissions import PermissionStore
from ..tools import build_default_registry
from ..tools.whatsapp_tool import ingest_whatsapp_notification

logger = logging.getLogger(__name__)


class CommandRequest(BaseModel):
    kind: str = Field(pattern="^(research|files_organize|script|general)$")
    input: dict[str, Any] = Field(default_factory=dict)


class ApprovalDecisionRequest(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")


class SynthesizeRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    voice: Optional[str] = None


class WhatsAppNotificationPayload(BaseModel):
    sender: str
    group_name: str = ""
    message_text: str
    timestamp_key: str = ""


class NovaBackendServices:
    """Shared container holding runtime services for both FastAPI and PySide6 UI."""

    def __init__(self, settings: Optional[NovaSettings] = None) -> None:
        self.settings = settings or get_settings()
        self.repo = NovaRepository(settings=self.settings)
        self.llm = LLMRouter(settings=self.settings, repo=self.repo)
        self.awake = KeepAwakeController()
        self.stt = STTEngine(settings=self.settings)
        self.tts = TTSEngine(settings=self.settings, repo=self.repo)
        self.approval_gate = ApprovalGate(repo=self.repo)
        self.screen_state = ScreenControllerState()
        self.permissions = PermissionStore(self.repo.local)
        self.desktop = DesktopController(self.screen_state, permissions=self.permissions)
        self.tools = build_default_registry(
            repo=self.repo,
            llm=self.llm,
            settings=self.settings,
            screen_state=self.screen_state,
            screen_controller=self.desktop,
            permission_store=self.permissions,
        )
        self.agent_loop = NovaAgentLoop(
            repo=self.repo,
            llm=self.llm,
            tools=self.tools,
            approval_gate=self.approval_gate,
        )
        self.job_runner = NovaJobRunner(repo=self.repo, agent_loop=self.agent_loop, tools=self.tools)
        self.scheduler = NovaScheduler(repo=self.repo, tools=self.tools, settings=self.settings)


def create_app(services: Optional[NovaBackendServices] = None) -> FastAPI:
    """Build FastAPI application with lifespan hooks and authenticated routes."""
    svc = services or NovaBackendServices()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if svc.repo.local.get_pref("prevent_sleep", True):
            svc.awake.enable(keep_display=True)
        svc.job_runner.start()
        svc.scheduler.start()
        mobile = asyncio.create_task(MobileWorker(svc.repo, svc.agent_loop).run())
        try:
            yield
        finally:
            mobile.cancel()
            await asyncio.gather(mobile, return_exceptions=True)
            browser_sess = getattr(svc.tools, "browser_session", None)
            if browser_sess is not None:
                await browser_sess.close()
            svc.scheduler.stop()
            await svc.job_runner.stop()
            svc.awake.disable()

    app = FastAPI(title="Nova Desktop Server", version="0.1.0", lifespan=lifespan)
    origins = [o.strip() for o in svc.settings.nova_allowed_origins.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins or ["http://127.0.0.1:8787"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    rate_buckets: dict[str, deque[float]] = defaultdict(deque)
    rate_limit_per_min = 120

    @app.middleware("http")
    async def security_and_rate_limit(request: Request, call_next):
        if request.url.path != "/health":
            client_ip = (request.client.host if request.client else "unknown") or "unknown"
            now = time.monotonic()
            bucket = rate_buckets[client_ip]
            while bucket and now - bucket[0] > 60.0:
                bucket.popleft()
            if len(bucket) >= rate_limit_per_min:
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={"detail": "Terlalu banyak permintaan. Coba lagi sebentar."},
                )
            bucket.append(now)
            if len(rate_buckets) > 256:
                stale_ips = [ip for ip, b in rate_buckets.items() if not b or now - b[-1] > 60.0]
                for ip in stale_ips:
                    rate_buckets.pop(ip, None)
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    app.state.services = svc

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "online",
            "awake": svc.awake.active,
            "active_mode": (svc.repo.get_active_mode() or {}).get("name"),
        }

    @app.post("/commands", status_code=status.HTTP_202_ACCEPTED)
    async def enqueue_command(
        body: CommandRequest,
        user: AuthenticatedUser = Depends(require_auth),
    ) -> dict[str, Any]:
        job = svc.repo.create_job(body.kind, body.input, user_id=user.user_id)
        await svc.job_runner.enqueue(job["id"])
        return {"job_id": job["id"], "status": job["status"]}

    @app.get("/commands/{job_id}")
    async def get_command_status(
        job_id: str,
        _user: AuthenticatedUser = Depends(require_auth),
    ) -> dict[str, Any]:
        job = svc.repo.get_job(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job tidak ditemukan.")
        return {
            "id": job["id"],
            "status": job["status"],
            "progress": job.get("progress", 0),
            "progress_label": job.get("progress_label", ""),
            "result": job.get("result"),
            "error": job.get("error"),
        }

    @app.post("/approvals/{approval_id}")
    async def decide_approval(
        approval_id: str,
        body: ApprovalDecisionRequest,
        _user: AuthenticatedUser = Depends(require_auth),
    ) -> dict[str, Any]:
        updated = svc.repo.decide_approval(approval_id, body.decision)
        if not updated:
            raise HTTPException(status_code=404, detail="Permintaan persetujuan tidak ditemukan.")
        if updated.get("_conflict"):
            raise HTTPException(
                status_code=409,
                detail=f"Persetujuan sudah berstatus '{updated['status']}'.",
            )
        exec_result = None
        if updated["status"] == "approved":
            try:
                exec_result = await svc.agent_loop.execute_approved_action(approval_id)
            except Exception:
                logger.exception("Approved action execution failed for %s", approval_id)
                raise HTTPException(status_code=500, detail="Eksekusi aksi gagal di desktop.") from None
        return {"id": updated["id"], "status": updated["status"], "result": exec_result}

    @app.post("/modes/{mode_id}/activate")
    async def activate_mode(
        mode_id: str,
        user: AuthenticatedUser = Depends(require_auth),
    ) -> dict[str, Any]:
        tool = svc.tools.get("modes_activate")
        if tool is None:
            raise HTTPException(status_code=500, detail="Tool mode tidak tersedia.")
        res = await tool.execute({"mode_name": mode_id}, user_id=user.user_id)
        if not res.get("ok"):
            raise HTTPException(status_code=404, detail=res.get("message", "Mode tidak ditemukan."))
        return res

    @app.get("/status")
    async def get_status(_user: AuthenticatedUser = Depends(require_auth)) -> dict[str, Any]:
        """Desktop online status, permissions (read-only from mobile), and AI provider info."""
        prefs = svc.repo.local.all_prefs()
        return {
            "desktop_online": True,
            "permissions": svc.permissions.snapshot(),
            "screen_stopped": svc.screen_state.is_stopped,
            "uac_active": bool(is_uac_prompt_active()),
            "brain_mode": str(prefs.get("ai_brain_mode", "auto")),
            "gemini_model": svc.settings.gemini_model,
            "active_mode": (svc.repo.get_active_mode() or {}).get("name"),
            "awake": svc.awake.active,
            "last_action": svc.desktop.last_action,
        }

    @app.get("/screen/live")
    async def screen_live(
        max_width: int = 1280,
        _user: AuthenticatedUser = Depends(require_auth),
    ) -> dict[str, Any]:
        """Live view frame of the desktop screen + Nova cursor/controller status (in memory)."""
        import base64
        import time as _time

        if not svc.permissions.is_granted("screen_capture"):
            raise HTTPException(
                status_code=403,
                detail="Izin tangkapan layar belum diberikan di desktop. Izin hanya bisa diberikan Alvin di desktop.",
            )
        cap_w = max(320, min(1920, int(max_width)))
        png = await asyncio.to_thread(svc.desktop.screenshot_png, cap_w)
        if not png:
            raise HTTPException(status_code=503, detail="Tangkapan layar tidak tersedia.")
        w, h = svc.desktop.screen_size()
        cx, cy = svc.desktop.cursor_pos()
        return {
            "window_title": svc.desktop.foreground_title(),
            "screen": [w, h],
            "cursor": [cx, cy],
            "status": svc.desktop.status_text,
            "last_action": svc.desktop.last_action,
            "stopped": svc.screen_state.is_stopped,
            "frame_base64": base64.b64encode(png).decode("ascii"),
            "ts": _time.time(),
        }

    @app.post("/screen/stop")
    async def screen_stop(_user: AuthenticatedUser = Depends(require_auth)) -> dict[str, Any]:
        svc.screen_state.trigger_stop()
        svc.desktop._record("stop", "Kontrol Layar dihentikan.")
        return {"ok": True, "stopped": True}

    @app.post("/screen/resume")
    async def screen_resume(_user: AuthenticatedUser = Depends(require_auth)) -> dict[str, Any]:
        svc.screen_state.reset()
        svc.desktop._record("resume", "Kontrol Layar siap kembali.")
        return {"ok": True, "stopped": False}

    @app.get("/briefing")
    async def get_briefing(_user: AuthenticatedUser = Depends(require_auth)) -> Response:
        summaries = svc.repo.list_summaries(limit=5)
        if not summaries:
            return Response(status_code=status.HTTP_204_NO_CONTENT)
        latest = summaries[0]
        return Response(
            content=json.dumps(
                {
                    "text": latest["short_text"],
                    "date": latest["summary_date"],
                    "origin": latest["origin"],
                    "items": summaries,
                },
                ensure_ascii=False,
            ),
            media_type="application/json",
            status_code=status.HTTP_200_OK,
        )

    @app.post("/speech/transcribe")
    async def transcribe_speech(
        audio: UploadFile = File(...),
        _user: AuthenticatedUser = Depends(require_auth),
    ) -> dict[str, str]:
        max_audio_bytes = 25 * 1024 * 1024
        raw = await audio.read(max_audio_bytes + 1)
        if not raw:
            raise HTTPException(status_code=400, detail="Audio kosong.")
        if len(raw) > max_audio_bytes:
            raise HTTPException(status_code=413, detail="Ukuran audio melebihi batas 25 MB.")
        return await asyncio.to_thread(svc.stt.transcribe_bytes, raw)

    @app.post("/speech/synthesize")
    async def synthesize_speech(
        body: SynthesizeRequest,
        _user: AuthenticatedUser = Depends(require_auth),
    ) -> Response:
        try:
            audio_bytes, provider = await svc.tts.synthesize(body.text, voice_override=body.voice)
        except Exception:
            logger.exception("TTS synthesis failed")
            raise HTTPException(status_code=503, detail="Sintesis suara sedang tidak tersedia.") from None
        media = "audio/mpeg" if provider == "edge-tts" else "audio/wav"
        return Response(content=audio_bytes, media_type=media, headers={"X-Nova-TTS-Provider": provider})

    @app.post("/integrations/whatsapp")
    async def whatsapp_webhook(
        body: WhatsAppNotificationPayload,
        user: AuthenticatedUser = Depends(require_auth),
        x_nova_webhook_secret: Optional[str] = Header(default=None),
    ) -> dict[str, Any]:
        expected_secret = svc.settings.get_secret("whatsapp_webhook_secret")
        if expected_secret and (x_nova_webhook_secret or "").strip() != expected_secret:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Webhook secret tidak cocok.")
        return ingest_whatsapp_notification(
            svc.repo,
            user_id=user.user_id,
            sender=body.sender,
            group_name=body.group_name,
            message_text=body.message_text,
            timestamp_key=body.timestamp_key,
        )

    @app.websocket("/chat")
    async def websocket_chat(websocket: WebSocket) -> None:
        user = await verify_websocket_auth(websocket, svc.settings)
        if user is None:
            return
        await websocket.accept()
        try:
            while True:
                raw = await websocket.receive_text()
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    await websocket.send_json({"type": "error", "text": "Format JSON tidak valid."})
                    continue

                mtype = msg.get("type")
                if mtype == "approval_response":
                    aid = str(msg.get("approval_id", ""))
                    decision = str(msg.get("decision", ""))
                    updated = svc.repo.decide_approval(aid, decision)
                    if not updated or updated.get("_conflict"):
                        await websocket.send_json({"type": "error", "text": "Persetujuan tidak tersedia atau sudah diputuskan."})
                        continue
                    if updated["status"] == "approved":
                        res = await svc.agent_loop.execute_approved_action(aid)
                        await websocket.send_json({"type": "assistant_done", "text": f"Aksi disetujui dan dijalankan: {res}"})
                    else:
                        await websocket.send_json({"type": "assistant_done", "text": "Oke, aksi dibatalkan sesuai keputusanmu."})
                    continue

                if mtype == "user_message":
                    text = str(msg.get("text", "")).strip()
                    if not text:
                        continue

                    async def _send_chunk(chunk: str) -> None:
                        await websocket.send_json({"type": "assistant_chunk", "text": chunk})

                    loop = NovaAgentLoop(
                        repo=svc.repo,
                        llm=svc.llm,
                        tools=svc.tools,
                        approval_gate=svc.approval_gate,
                        on_chunk=_send_chunk,
                    )
                    res = await loop.run(text, user_id=user.user_id)
                    for approval in res.pending_approvals:
                        await websocket.send_json({"type": "approval_request", "approval": approval})
                    await websocket.send_json(
                        {
                            "type": "assistant_done",
                            "text": res.reply,
                            "provider": res.provider,
                            "fallback_used": res.fallback_used,
                        }
                    )
        except WebSocketDisconnect:
            pass

    return app
