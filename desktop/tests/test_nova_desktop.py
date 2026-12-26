"""Automated test suite for Nova Desktop backend, security, voice utilities, and PySide6 UI."""

from __future__ import annotations

import asyncio
import base64
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock

import jwt
import numpy as np
import pytest
from fastapi.testclient import TestClient

from nova_desktop.agent.approval import ApprovalGate
from nova_desktop.agent.llm import LLMResponse
from nova_desktop.agent.loop import NovaAgentLoop
from nova_desktop.api.app import NovaBackendServices, create_app
from nova_desktop.config import NovaSettings
from nova_desktop.db.local_store import LocalStore
from nova_desktop.db.repositories import NovaRepository
from nova_desktop.db.supabase_client import SupabaseGateway
from nova_desktop.speech.audio_io import compute_spectrum_bars
from nova_desktop.speech.voices import detect_language
from nova_desktop.system.hotkey import (
    VK_CONTROL,
    VK_ESCAPE,
    VK_MENU,
    VK_SHIFT,
    VK_SPACE,
    ChordDetector,
)
from nova_desktop.system.desktop_controller import DesktopController
from nova_desktop.system.permissions import PermissionStore
from nova_desktop.tools import build_default_registry
from nova_desktop.tools.screen_tool import SENSITIVE_WINDOW_RE, ScreenControllerState
from nova_desktop.tools.whatsapp_tool import ingest_whatsapp_notification
import ringkas


@pytest.fixture(autouse=True)
def _no_os_keyring(monkeypatch):
    """Keep tests hermetic: never read/write this machine's Windows Credential Manager."""
    monkeypatch.setattr("nova_desktop.config.keyring", None)


def _make_services(tmp_path: Path, **setting_overrides) -> NovaBackendServices:
    settings = NovaSettings(
        supabase_url="https://example.supabase.co",
        supabase_publishable_key="sb_publishable_test",
        supabase_jwt_secret="super-secret-jwt-test-key-32bytes",
        allowed_user_id="user-alvin-1",
        **setting_overrides,
    )
    local = LocalStore(db_path=tmp_path / "test_state.db")
    repo = NovaRepository(settings=settings, local=local, supabase=SupabaseGateway(settings))
    # Never let a real cached Supabase session from this machine leak into tests.
    repo.session_mgr.session = {}
    svc = NovaBackendServices(settings=settings)
    svc.repo = repo
    svc.llm.repo = repo
    svc.approval_gate = ApprovalGate(repo=repo)
    svc.screen_state.reset()
    svc.permissions = PermissionStore(repo.local)
    svc.desktop = DesktopController(svc.screen_state, permissions=svc.permissions)
    svc.tools = build_default_registry(
        repo=repo,
        llm=svc.llm,
        settings=settings,
        screen_state=svc.screen_state,
        screen_controller=svc.desktop,
        permission_store=svc.permissions,
    )
    svc.agent_loop = NovaAgentLoop(
        repo=repo,
        llm=svc.llm,
        tools=svc.tools,
        approval_gate=svc.approval_gate,
    )
    return svc


def _mint_jwt(secret: str, sub: str, exp_delta_sec: int = 3600) -> str:
    payload = {
        "sub": sub,
        "aud": "authenticated",
        "email": "alvin@example.com",
        "exp": int((datetime.now(timezone.utc) + timedelta(seconds=exp_delta_sec)).timestamp()),
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def test_auth_rejects_wrong_user_and_missing_token(tmp_path: Path) -> None:
    """T-01: Requests without token -> 401; wrong Google user -> 403; WebSocket invalid -> 4401."""
    svc = _make_services(tmp_path)
    client = TestClient(create_app(svc))

    assert client.get("/briefing").status_code == 401
    wrong_tok = _mint_jwt("super-secret-jwt-test-key-32bytes", "intruder-user")
    res = client.get("/briefing", headers={"Authorization": f"Bearer {wrong_tok}"})
    assert res.status_code == 403

    good_tok = _mint_jwt("super-secret-jwt-test-key-32bytes", "user-alvin-1")
    ok = client.get("/briefing", headers={"Authorization": f"Bearer {good_tok}"})
    assert ok.status_code == 204  # empty briefing initially

    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect("/chat?token=invalid-token") as ws:
            ws.receive_json()
    assert exc_info.value.code == 4401


@pytest.mark.asyncio
async def test_llm_router_fallbacks_to_gemini_on_deepseek_error(tmp_path: Path) -> None:
    """T-06: DeepSeek failure/429 falls back cleanly to Gemini."""
    svc = _make_services(tmp_path, deepseek_api_key="ds-test", gemini_api_key="gem-test")
    svc.llm._call_deepseek = AsyncMock(side_effect=RuntimeError("429 Too Many Requests"))  # type: ignore[method-assign]
    svc.llm._call_gemini_sync = lambda **_kw: LLMResponse(  # type: ignore[method-assign]
        text="Jawaban dari Gemini cadangan.",
        provider="gemini",
        model="gemini-2.5-flash",
    )
    resp = await svc.llm.chat_with_tools(
        system_prompt="Nova",
        messages=[{"role": "user", "content": "Halo"}],
        tools_schema=[],
    )
    assert resp.provider == "gemini"
    assert resp.fallback_used is True
    assert "Gemini" in resp.text


def test_dedupe_whatsapp_task_and_approval_expiry(tmp_path: Path) -> None:
    """T-03 & T-05: Duplicate messages do not create duplicate tasks; expired approvals cannot execute."""
    svc = _make_services(tmp_path)
    r1 = ingest_whatsapp_notification(
        svc.repo,
        user_id="user-alvin-1",
        sender="Dosen",
        group_name="Kelas IF-A",
        message_text="Deadline laporan praktikum Jumat pukul 20.00",
        timestamp_key="msg-100",
    )
    r2 = ingest_whatsapp_notification(
        svc.repo,
        user_id="user-alvin-1",
        sender="Dosen",
        group_name="Kelas IF-A",
        message_text="Deadline laporan praktikum Jumat pukul 20.00",
        timestamp_key="msg-100",
    )
    assert r1["task_created"] is True
    assert len(svc.repo.list_tasks()) == 1
    assert r2["task"]["id"] == r1["task"]["id"]

    # Expired approval (older than 1 hour)
    ap = svc.repo.create_approval("files_delete", {"tool_name": "files_delete", "arguments": {"paths": ["a.txt"]}})
    with svc.repo.local._connect() as conn:
        past = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        conn.execute("update approvals set expires_at=? where id=?", (past, ap["id"]))
    assert svc.repo.decide_approval(ap["id"], "approved")["_conflict"] is True
    assert svc.repo.get_approval(ap["id"])["status"] == "expired"


@pytest.mark.asyncio
async def test_destructive_tool_requires_approval_gate(tmp_path: Path) -> None:
    """T-04: When require_approval is enabled, destructive tool call creates pending approval first."""
    svc = _make_services(tmp_path)
    svc.repo.local.set_pref("require_approval", True)
    target = tmp_path / "important.txt"
    target.write_text("jangan hapus dulu", encoding="utf-8")

    # Mock LLM to request files_delete
    from nova_desktop.agent.llm import ToolCallRequest

    svc.llm.chat_with_tools = AsyncMock(  # type: ignore[method-assign]
        return_value=LLMResponse(
            text="Saya perlu izinmu sebelum menghapus berkas.",
            tool_calls=[ToolCallRequest(id="1", name="files_delete", arguments={"paths": [str(target)]})],
            provider="deepseek",
        )
    )
    turn = await svc.agent_loop.run("Hapus file important.txt", user_id="user-alvin-1")
    assert len(turn.pending_approvals) == 1
    assert target.exists()  # File MUST still exist before approval!

    aid = turn.pending_approvals[0]["id"]
    svc.repo.decide_approval(aid, "approved")
    exec_res = await svc.agent_loop.execute_approved_action(aid)
    assert exec_res["deleted_count"] == 1
    assert not target.exists()


@pytest.mark.asyncio
async def test_scripts_tool_blocks_path_traversal(tmp_path: Path) -> None:
    """Scripts tool must confine execution strictly to desktop/scripts/."""
    svc = _make_services(tmp_path)
    tool = svc.tools.get("scripts_run")
    assert tool is not None
    res = await tool.execute({"script_name": "../../outside.py"}, user_id="user-alvin-1")
    assert res["ok"] is False
    assert "ditolak" in res["message"].lower()


@pytest.mark.asyncio
async def test_command_queue_endpoint_returns_202(tmp_path: Path) -> None:
    """T-08: POST /commands queues job and returns 202 immediately."""
    svc = _make_services(tmp_path)
    tok = _mint_jwt("super-secret-jwt-test-key-32bytes", "user-alvin-1")
    with TestClient(create_app(svc)) as client:
        resp = client.post(
            "/commands",
            json={"kind": "research", "input": {"topic": "Cascade R-CNN"}},
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert resp.status_code == 202
        data = resp.json()
        assert "job_id" in data
        status_resp = client.get(
            f"/commands/{data['job_id']}",
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert status_resp.status_code == 200


def test_chord_detector_hotkey_state_machine() -> None:
    """Shift+Ctrl+Alt triggers only on clean release; typing another key cancels it."""
    events: list[str] = []
    cd = ChordDetector(
        on_toggle_listen=lambda: events.append("listen"),
        on_emergency_stop=lambda: events.append("stop"),
    )

    # Clean Shift+Ctrl+Alt press + release
    for vk in (VK_SHIFT, VK_CONTROL, VK_MENU):
        cd.handle_key(vk, True)
    assert events == []
    for vk in (VK_MENU, VK_CONTROL, VK_SHIFT):
        cd.handle_key(vk, False)
    assert events == ["listen"]

    # Polluted with Space -> triggers Ctrl+Alt+Space instead, not extra release trigger
    cd.handle_key(VK_SHIFT, True)
    cd.handle_key(VK_CONTROL, True)
    cd.handle_key(VK_MENU, True)
    cd.handle_key(VK_SPACE, True)
    cd.handle_key(VK_SPACE, False)
    for vk in (VK_MENU, VK_CONTROL, VK_SHIFT):
        cd.handle_key(vk, False)
    assert events == ["listen", "listen"]

    # Emergency stop Ctrl+Alt+Esc
    cd.handle_key(VK_CONTROL, True)
    cd.handle_key(VK_MENU, True)
    cd.handle_key(VK_ESCAPE, True)
    assert events[-1] == "stop"


def test_speech_helpers_and_sensitive_guard() -> None:
    """Verify language detection, 7-bar spectrum, Sumy summarizer, and sensitive window guard."""
    assert detect_language("Tolong ringkas tugas hari ini") == "id"
    assert detect_language("Please check my schedule for tomorrow") == "en"

    silence = np.zeros(320, dtype=np.float32)
    rms_s, bars_s = compute_spectrum_bars(silence)
    assert rms_s == 0.0 and bars_s == [0.0] * 7

    tone = 0.25 * np.sin(2 * np.pi * 440 * np.arange(320) / 16000.0).astype(np.float32)
    rms_t, bars_t = compute_spectrum_bars(tone)
    assert rms_t > 0.1 and len(bars_t) == 7 and max(bars_t) > 0.0

    assert SENSITIVE_WINDOW_RE.search("1Password - Vault")
    assert SENSITIVE_WINDOW_RE.search("BCA Mobile - Masukkan PIN")
    assert SENSITIVE_WINDOW_RE.search("Kode OTP Telegram")
    assert not SENSITIVE_WINDOW_RE.search("Laporan Algoritma.docx")
    assert not SENSITIVE_WINDOW_RE.search("Library - Visual Studio Code")
    assert not SENSITIVE_WINDOW_RE.search("Pinterest - Chrome")

    summary = ringkas.summarize("Rapat pindah ke jam 10.00.\nRalat rapat diundur ke 14.00.", limit=1)
    assert "14.00" in summary


@pytest.mark.asyncio
async def test_server_ai_proxy_chat_and_ollama_fallback(tmp_path: Path) -> None:
    """Verify server ai-proxy routing (zero local AI keys) and Ollama local fallback."""
    svc = _make_services(tmp_path)
    tok = _mint_jwt("super-secret-jwt-test-key-32bytes", "user-alvin-1")
    svc.repo.session_mgr.session = {"access_token": tok, "user": {"id": "user-alvin-1"}}
    svc.llm._call_server_proxy_chat = AsyncMock(  # type: ignore[method-assign]
        return_value=LLMResponse(
            text="Dijawab melalui Supabase ai-proxy.",
            provider="deepseek",
            model="deepseek-chat",
        )
    )
    resp = await svc.llm.chat_with_tools(
        system_prompt="Nova",
        messages=[{"role": "user", "content": "Halo"}],
        tools_schema=[],
    )
    assert resp.provider == "deepseek"
    assert "ai-proxy" in resp.text

    # When ai-proxy raises error, router falls back automatically to Ollama local brain
    svc.llm._call_server_proxy_chat = AsyncMock(side_effect=RuntimeError("offline"))  # type: ignore[method-assign]
    svc.llm._call_ollama = AsyncMock(  # type: ignore[method-assign]
        return_value=LLMResponse(
            text="Dijawab oleh Ollama lokal.",
            provider="ollama",
            model="qwen2.5:3b",
        )
    )
    resp_oll = await svc.llm.chat_with_tools(
        system_prompt="Nova",
        messages=[{"role": "user", "content": "Halo offline"}],
        tools_schema=[],
    )
    assert resp_oll.provider == "ollama"
    assert resp_oll.fallback_used is True


@pytest.mark.asyncio
async def test_piper_offline_tts_and_pcm_16k_decode(tmp_path: Path) -> None:
    """Verify local Piper model resolution, WAV synthesis, and PyAV 16 kHz decode compatibility."""
    from nova_desktop.speech.audio_io import SAMPLE_RATE, decode_audio_bytes_to_pcm

    svc = _make_services(tmp_path)
    id_model = svc.settings.resolve_piper_model("id")
    if id_model is None:
        pytest.skip("Local Piper id_ID model not present")
    wav_bytes = svc.tts._piper_tts("Halo Alvin.", id_model)
    assert wav_bytes[:4] == b"RIFF"
    pcm, sr = decode_audio_bytes_to_pcm(wav_bytes, target_rate=SAMPLE_RATE)
    assert sr == SAMPLE_RATE and pcm.size > 1000


def test_qt_ui_offscreen_render_and_pill_states(tmp_path: Path) -> None:
    """Render full NovaMainWindow & NovaPillWindow offscreen across themes & Liquid Glass presets."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtWidgets import QApplication
    from nova_desktop.ui.main_window import NovaMainWindow

    app = QApplication.instance() or QApplication([])
    svc = _make_services(tmp_path)
    win = NovaMainWindow(svc)
    win.show()
    win._enter_workspace()
    for page in ("beranda", "tugas", "suara", "mode", "pengaturan"):
        win.navigate(page)
        app.processEvents()

    for glass in ("Light", "Medium", "Bold", "Off"):
        win._on_pref_changed("glass_effect", glass)
        app.processEvents()

    win._on_pref_changed("theme", "light")
    app.processEvents()
    win._on_pref_changed("theme", "dark")
    app.processEvents()

    for st in ("idle", "listening", "thinking", "speaking", "waiting_approval", "error"):
        win.pill.set_state(st)
        app.processEvents()
    win.pill.show_answer_card("Ada 2 hal penting: tenggat Algoritma Jumat 20.00.", seconds=4)
    app.processEvents()
    win.pill.show_approval_card("ap-1", "Pindahkan 8 berkas dari Unduhan ke Kuliah?")
    app.processEvents()
    win.pill.clear_card()

    # Verify all Liquid Glass integration dialogs construct cleanly with active palette
    from nova_desktop.ui.views.pengaturan_view import (
        ActivityLogDialog,
        AIKeysDialog,
        DiscordIntegrationDialog,
        GoogleWorkspaceDialog,
        WhatsAppIntegrationDialog,
    )

    for dlg in (
        GoogleWorkspaceDialog(svc.settings, win._palette, parent=win),
        WhatsAppIntegrationDialog(svc.settings, {}, win._palette, parent=win),
        DiscordIntegrationDialog(svc.settings, win._palette, parent=win),
        AIKeysDialog(svc.settings, {}, win._palette, parent=win),
        ActivityLogDialog([], win._palette, parent=win),
    ):
        assert dlg.width() > 0
        dlg.close()

    win._force_quit = True
    win.close()


def test_whatsapp_send_requires_approval_and_webhook_secret(tmp_path: Path) -> None:
    """WhatsApp outbound tool requires approval gate; webhook secret rejects wrong headers."""
    from nova_desktop.agent.approval import ApprovalGate, ToolRisk

    svc = _make_services(tmp_path, whatsapp_webhook_secret="pin-1234")
    send_tool = svc.tools.get("whatsapp_send_message")
    assert send_tool is not None
    assert ApprovalGate.requires_approval(send_tool.risk) is True
    assert send_tool.risk == ToolRisk.DESTRUCTIVE

    tok = _mint_jwt("super-secret-jwt-test-key-32bytes", "user-alvin-1")
    with TestClient(create_app(svc)) as client:
        bad = client.post(
            "/integrations/whatsapp",
            json={"sender": "Dosen", "group_name": "IF-A", "message_text": "Deadline besok"},
            headers={"Authorization": f"Bearer {tok}", "X-Nova-Webhook-Secret": "wrong"},
        )
        assert bad.status_code == 401
        good = client.post(
            "/integrations/whatsapp",
            json={"sender": "Dosen", "group_name": "IF-A", "message_text": "Deadline besok"},
            headers={"Authorization": f"Bearer {tok}", "X-Nova-Webhook-Secret": "pin-1234"},
        )
        assert good.status_code == 200
        assert good.json()["task_created"] is True


def test_pill_idle_keeps_capsule_and_customization(tmp_path: Path) -> None:
    """Nova Pill idle never collapses into a dot; customization applies live."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from nova_desktop.ui.pill import NovaPillWindow

    app = QApplication.instance() or QApplication([])
    pill = NovaPillWindow(size_name="Sedang", auto_shrink=True)
    pill.show()
    app.processEvents()
    pill.set_state("idle")
    app.processEvents()
    w0, h0 = pill.width(), pill.height()
    assert pill.isVisible()
    assert w0 > 150 and h0 > 40
    assert pill.waveform.isVisible() and pill.mic_btn.isVisible() and pill.stop_btn.isVisible()

    # Auto-dim/auto-close is disabled so Nova Pill stays fully visible at all times.
    pill._dim_idle()
    app.processEvents()
    assert pill.isVisible()
    assert (pill.width(), pill.height()) == (w0, h0)
    assert pill._shrunk is False
    assert pill.waveform.isVisible() and pill.mic_btn.isVisible() and pill.stop_btn.isVisible()
    assert pill.windowOpacity() == 1.0

    # Active listening stays at full opacity with mic button enabled.
    pill.set_state("listening")
    app.processEvents()
    assert pill._shrunk is False
    assert pill.windowOpacity() == 1.0

    pill.apply_customization(
        size_name="Besar",
        style_name="Minimal",
        accent_name="Sian",
        opacity=0.6,
        auto_shrink=False,
        always_on_top=False,
    )
    app.processEvents()
    assert pill._style_name == "Minimal"
    assert not pill.waveform.isVisible() and not pill.stop_btn.isVisible()
    assert pill.mic_btn.isVisible()
    assert pill._accent_name == "Sian"
    assert abs(pill.windowOpacity() - 0.6) < 0.02
    assert not bool(pill.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)

    pill.apply_style("Ringkas")
    app.processEvents()
    assert pill.waveform.isVisible() and not pill.stop_btn.isVisible()

    pill.set_opacity(2.0)
    assert pill._opacity == 1.0
    pill.set_opacity(0.1)
    assert pill._opacity == 0.45
    pill.set_opacity(1.0)
    pill.set_always_on_top(True)
    assert bool(pill.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
    pill.close()


def test_qt_pill_customization_prefs_and_live_view(tmp_path: Path) -> None:
    """Settings customization emits prefs, applies to live Nova Pill, and updates preview."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtWidgets import QApplication
    from nova_desktop.ui.main_window import NovaMainWindow

    app = QApplication.instance() or QApplication([])
    svc = _make_services(tmp_path)
    win = NovaMainWindow(svc)
    win.show()
    win._enter_workspace()
    win.refresh_all_views()
    app.processEvents()

    view = win.pengaturan_view
    view._emit_pill_pref("pill_style", "Ringkas")
    view._emit_pill_pref("pill_accent", "Langit")
    view._pill_opacity_slider.setValue(70)
    view._emit_pill_pref("pill_size", "Besar")
    view._emit_pill_pref("pill_always_on_top", False)
    view._emit_pill_pref("pill_auto_shrink", True)
    app.processEvents()

    assert svc.repo.local.get_pref("pill_style") == "Ringkas"
    assert svc.repo.local.get_pref("pill_accent") == "Langit"
    assert abs(float(svc.repo.local.get_pref("pill_opacity")) - 0.7) < 0.001
    assert svc.repo.local.get_pref("pill_size") == "Besar"
    assert svc.repo.local.get_pref("pill_auto_shrink") is True

    assert win.pill._style_name == "Ringkas"
    from PySide6.QtCore import Qt
    win._sync_foreground_pill(Qt.ApplicationState.ApplicationActive)
    assert not win.pill.isVisible()
    win._sync_foreground_pill(Qt.ApplicationState.ApplicationInactive)
    assert win.pill.isVisible() and win.pill.waveform.isVisible() and not win.pill.stop_btn.isVisible()
    assert win.pill._accent_name == "Langit"
    assert win.pill._size_name == "Besar"
    assert abs(win.pill._opacity - 0.7) < 0.01
    assert win.pill._auto_shrink is True
    assert win.cursor_overlay._accent.green() == 139  # Langit = (61, 139, 255)
    assert "Ringkas" in view._pv_cap.text() and "Langit" in view._pv_cap.text()
    assert "70%" in view._pv_cap.text()

    win._on_pref_changed("ai_live_view_enabled", False)
    assert win.live_view.pref_enabled is False
    # Cursor controller callbacks route through the Qt bridge onto the overlay.
    win._on_cursor_glide(400, 300, "Menunjuk tombol", 0)
    win._on_cursor_click(400, 300, "left")
    app.processEvents()
    assert win.cursor_overlay._cursor_visible is True
    assert win.live_view.isVisible() is False  # pref off: Live View does not auto-open
    win._on_pref_changed("ai_live_view_enabled", True)
    assert win.live_view.pref_enabled is True
    assert svc.repo.local.get_pref("ai_live_view_enabled") is True
    win._stop_desktop_control()
    assert win._screen_state.is_stopped is True
    assert win.live_view._stop_btn.isEnabled() is False
    win._resume_desktop_control()
    assert win._screen_state.is_stopped is False

    win._force_quit = True
    win.close()


def test_desktop_controller_dry_run_and_guards(monkeypatch) -> None:
    """Controller maps coords, honors emergency stop + sensitive window guards, no real input."""
    from nova_desktop.system import desktop_controller as dc

    state = dc.ScreenControllerState()
    ctrl = dc.DesktopController(state, dry_run=True)
    glides: list[tuple[int, int, str, int]] = []
    clicks: list[tuple[int, int, str]] = []
    ctrl.on_cursor_glide = lambda px, py, label, dur: glides.append((px, py, label, dur))
    ctrl.on_cursor_click = lambda px, py, button: clicks.append((px, py, button))
    monkeypatch.setattr(dc, "primary_screen_size", lambda: (1920, 1080))

    moved = ctrl.move_to_norm(500, 500, label="Tengah layar")
    assert moved["ok"] is True
    assert moved["cursor"] == [round(0.5 * 1919), round(0.5 * 1079)]
    assert glides and glides[-1][2] == "Tengah layar"

    clicked = ctrl.click_at_norm(250, 750, label="Tombol Simpan", button="right", double=True)
    assert clicked["ok"] is True and clicked["button"] == "right"
    assert clicks[-1][:2] == tuple(clicked["clicked"]) and clicks[-1][2] == "right"

    assert ctrl.drag_norm(100, 100, 300, 400, label="Geser")["ok"] is True
    assert ctrl.scroll("down", 3, x_norm=500, y_norm=500)["ok"] is True
    typed = ctrl.type_text("Halo Indonesia")
    assert typed["ok"] is True and typed["typed_chars"] == len("Halo Indonesia")
    pressed = ctrl.press_keys("ctrl+s")
    assert pressed["ok"] is True and len(pressed["keys"]) == 2
    assert ctrl.press_keys("bukan+tombol")["ok"] is False
    assert ctrl.focus_window_by_title("Notepad")["ok"] is True
    assert ctrl.open_item("https://example.com")["ok"] is True
    assert ctrl.normalize_to_px(0, 0) == (0, 0)
    assert ctrl.normalize_to_px(1000, 1000) == (1919, 1079)

    state.trigger_stop()
    blocked = ctrl.click_at_norm(500, 500)
    assert blocked["ok"] is False and "berhenti darurat" in blocked["message"]
    assert ctrl.type_text("x")["ok"] is False
    assert ctrl.press_keys("enter")["ok"] is False
    state.reset()
    assert ctrl.move_to_norm(10, 10)["ok"] is True

    # Sensitive foreground window blocks real (non-dry-run) input before any Win32 call.
    detect_uac = dc.is_uac_prompt_active
    monkeypatch.setattr(dc, "is_uac_prompt_active", lambda: False)
    monkeypatch.setattr(dc, "get_foreground_window_title", lambda: "BCA Mobile - Masukkan PIN")
    real = dc.DesktopController(state, dry_run=False)
    res = real.click_at_norm(500, 500)
    assert res["ok"] is False and "sensitif" in res["message"].lower()
    res_move = real.move_to_norm(500, 500)
    assert res_move["ok"] is False and "sensitif" in res_move["message"].lower()
    inspect_state = dc.DesktopController(state, dry_run=True)
    assert inspect_state.open_item("https://example.com")["ok"] is True

    # UAC prompt detection blocks real input and asks Alvin to decide on the laptop.
    monkeypatch.setattr(dc, "is_uac_prompt_active", detect_uac)
    monkeypatch.setattr(dc, "get_foreground_window_title", lambda: "User Account Control")
    assert dc.is_uac_prompt_active() is True
    real_uac = dc.DesktopController(state, dry_run=False)
    uac_res = real_uac.click_at_norm(500, 500)
    assert uac_res["ok"] is False and ("uac" in uac_res["message"].lower() or "izin" in uac_res["message"].lower())


def test_desktop_key_combo_parsing() -> None:
    from nova_desktop.system import desktop_controller as dc

    assert dc.vk_for_key("enter") == dc.VK_RETURN
    assert dc.parse_key_combo("ctrl+shift+s") == [
        dc.KEY_NAME_TO_VK["ctrl"],
        dc.KEY_NAME_TO_VK["shift"],
        ord("S"),
    ]
    assert dc.parse_key_combo("alt+f4")[-1] == dc.KEY_NAME_TO_VK["f4"]
    assert dc.parse_key_combo("plus") == [dc.KEY_NAME_TO_VK["plus"]]
    with pytest.raises(ValueError):
        dc.parse_key_combo("")
    with pytest.raises(ValueError):
        dc.parse_key_combo("ctrl+")


def test_screen_controller_tools_registered_and_need_approval(tmp_path: Path) -> None:
    """All Nova cursor/controller tools are registered with correct risk & approval gates."""
    from nova_desktop.agent.approval import ApprovalGate as _Gate, ToolRisk
    from nova_desktop.tools.news_tool import NewsBriefingTool

    svc = _make_services(tmp_path)
    names = {t.name for t in svc.tools.all_tools()}
    expected = {
        "screen_inspect",
        "screen_task",
        "screen_click",
        "screen_move_cursor",
        "screen_type",
        "screen_key",
        "screen_scroll",
        "screen_drag",
        "screen_list_windows",
        "screen_focus_window",
        "screen_open",
        "news_briefing",
    }
    assert expected <= names
    assert svc.tools.get("screen_move_cursor").risk == ToolRisk.READ
    assert svc.tools.get("screen_list_windows").risk == ToolRisk.READ
    assert _Gate.requires_approval(ToolRisk.READ) is False
    inspect_tool = svc.tools.get("screen_inspect")
    assert inspect_tool.risk == ToolRisk.READ
    assert "seluruh layar" in inspect_tool.describe_action({})
    # Screen access is asked once when revoked: dynamic approval until granted, then no more prompts.
    svc.permissions.revoke("screen_capture")
    assert inspect_tool.requires_approval({}) is True
    svc.permissions.grant("screen_capture")
    assert inspect_tool.requires_approval({}) is False
    svc.permissions.revoke("screen_capture")
    assert inspect_tool.requires_approval({}) is True
    for name in (
        "screen_task",
        "screen_click",
        "screen_type",
        "screen_key",
        "screen_scroll",
        "screen_drag",
        "screen_focus_window",
    ):
        tool = svc.tools.get(name)
        assert tool.risk == ToolRisk.SENSITIVE_WRITE
        assert _Gate.requires_approval(tool.risk) is True

    open_tool = svc.tools.get("screen_open")
    assert open_tool is not None
    assert open_tool.requires_approval({"target": "whatsapp"}) is False
    assert open_tool.requires_approval({"target": "notepad"}) is False
    assert open_tool.requires_approval({"target": "powershell"}) is True
    assert open_tool.requires_approval({"target": "run.bat"}) is True
    assert open_tool.requires_approval({"target": "calc & whoami"}) is True
    task_tool = svc.tools.get("screen_task")
    assert "tugas di layar" in task_tool.describe_action({"instruction": "buka notepad lalu ketik halo"}).lower()
    assert "tanpa klik" in task_tool.describe_action({"instruction": "tunjukkan tombol simpan", "mode": "show"}).lower()
    click_tool = svc.tools.get("screen_click")
    assert "Klik" in click_tool.describe_action({"label": "Simpan"})
    assert "Halo" in svc.tools.get("screen_type").describe_action({"text": "Halo"})
    assert "ctrl+s" in svc.tools.get("screen_key").describe_action({"keys": "ctrl+s"})
    news_tool = svc.tools.get("news_briefing")
    assert isinstance(news_tool, NewsBriefingTool) and news_tool.llm is svc.llm


def test_live_view_window_captures_frame_offscreen(tmp_path: Path) -> None:
    """Nova Live View streams in-memory frames + cursor/controller status on demand."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtWidgets import QApplication
    from nova_desktop.system.desktop_controller import DesktopController, ScreenControllerState
    from nova_desktop.ui.live_view import NovaLiveViewWindow

    app = QApplication.instance() or QApplication([])
    state = ScreenControllerState()
    ctrl = DesktopController(state, dry_run=True)
    calls: list[int] = []

    def fake_live_frame(max_width: int = 960):
        calls.append(max_width)
        return bytes([58, 70, 230] * (64 * 36)), 64, 36

    ctrl.live_frame = fake_live_frame  # type: ignore[method-assign]
    ctrl.cursor_pos = lambda: (320, 240)  # type: ignore[method-assign]
    ctrl.screen_size = lambda: (1920, 1080)  # type: ignore[method-assign]
    ctrl.foreground_title = lambda: "Notepad - catatan.txt"  # type: ignore[method-assign]
    ctrl.status_text = "Mengetik teks"
    ctrl.last_action = "type_text"

    view = NovaLiveViewWindow(ctrl, state, capture_interval_ms=100_000, pref_enabled=True)
    assert calls == []
    view.show()
    deadline = time.time() + 3.0
    while view.last_pixmap is None and time.time() < deadline:
        app.processEvents()
        time.sleep(0.02)
    assert view.last_pixmap is not None and view.last_pixmap.width() == 64
    assert "(320, 240)" in view._cursor_lbl.text()
    assert "Notepad" in view._window_lbl.text()
    assert "Mengetik teks" in view._action_lbl.text()
    assert "Live · Siap" in view._state_chip.text()

    events: list[str] = []
    view.stop_requested.connect(lambda: events.append("stop"))
    view.resume_requested.connect(lambda: events.append("resume"))
    view.set_stopped(True)
    assert not view._stop_btn.isEnabled() and view._resume_btn.isEnabled()
    assert "dijeda" in view._state_chip.text()
    view._resume_btn.click()
    view.set_stopped(False)
    assert view._stop_btn.isEnabled()
    view._stop_btn.click()
    assert events == ["resume", "stop"]

    view.set_pref_enabled(False)
    app.processEvents()
    assert view.isVisible() is False
    view.close()


@pytest.mark.asyncio
async def test_news_briefing_tool_uses_rss_and_llm(tmp_path: Path) -> None:
    """news_briefing aggregates RSS items, summarizes with AI, and falls back to digest."""
    from nova_desktop.tools.news_tool import NewsBriefingTool

    svc = _make_services(tmp_path)
    items = [
        {"title": "AI lokal makin cepat", "link": "https://example.com/a", "published": "", "source": "Google News Teknologi", "topic": "teknologi"},
        {"title": "Startup Indonesia rilis model baru", "link": "https://example.com/b", "published": "", "source": "Tempo", "topic": "umum"},
    ]

    class _FakeLLM:
        def __init__(self) -> None:
            self.calls = 0

        async def chat_with_tools(self, **kwargs):
            self.calls += 1
            assert "DATA" in kwargs["system_prompt"]
            return LLMResponse(text="Briefing AI: AI lokal makin cepat dan startup rilis model baru.", provider="gemini")

    fake = _FakeLLM()
    tool = NewsBriefingTool(repo=svc.repo, llm=fake)  # type: ignore[arg-type]
    original_fetch = NewsBriefingTool._fetch_headlines
    NewsBriefingTool._fetch_headlines = staticmethod(lambda topic, limit: (items[:limit], ["Google News Teknologi", "Tempo"]))  # type: ignore[assignment]
    try:
        res = await tool.execute({"topic": "teknologi", "limit": 5}, user_id=svc.repo.active_user_id)
        assert res["ok"] is True and res["used_ai"] is True
        assert res["provider"] == "gemini" and fake.calls == 1
        assert "Briefing AI" in res["summary"]
        assert res["sources"] == ["Google News Teknologi", "Tempo"]
        saved = svc.repo.list_summaries(limit=2)
        assert saved and "Briefing AI" in saved[0]["short_text"]

        class _OfflineLLM:
            async def chat_with_tools(self, **kwargs):
                return LLMResponse(text="", provider="none")

        fallback_tool = NewsBriefingTool(repo=svc.repo, llm=_OfflineLLM())  # type: ignore[arg-type]
        res2 = await fallback_tool.execute({"topic": "teknologi", "limit": 5}, user_id=svc.repo.active_user_id)
        assert res2["ok"] is True and res2["used_ai"] is False and res2["provider"] == "template"
        assert "AI lokal makin cepat" in res2["summary"]
    finally:
        NewsBriefingTool._fetch_headlines = original_fetch  # type: ignore[assignment]


def test_screen_live_view_api_endpoints(tmp_path: Path) -> None:
    """Desktop API exposes live screen frames in memory + emergency stop/resume."""
    svc = _make_services(tmp_path)
    svc.desktop.screenshot_png = lambda max_width=1280, check_sensitive=False: b"PNGDATA"  # type: ignore[method-assign]
    svc.desktop.cursor_pos = lambda: (120, 340)  # type: ignore[method-assign]
    svc.desktop.screen_size = lambda: (1920, 1080)  # type: ignore[method-assign]
    svc.desktop.foreground_title = lambda: "Nova Test"  # type: ignore[method-assign]
    tok = _mint_jwt("super-secret-jwt-test-key-32bytes", "user-alvin-1")
    headers = {"Authorization": f"Bearer {tok}"}
    with TestClient(create_app(svc)) as client:
        # When screen capture permission is revoked on the desktop, mobile receives 403.
        svc.permissions.revoke("screen_capture")
        denied = client.get("/screen/live?max_width=640", headers=headers)
        assert denied.status_code == 403
        svc.permissions.grant("screen_capture")
        live = client.get("/screen/live?max_width=640", headers=headers)
        assert live.status_code == 200
        data = live.json()
        assert base64.b64decode(data["frame_base64"]) == b"PNGDATA"
        assert data["cursor"] == [120, 340] and data["screen"] == [1920, 1080]
        assert data["window_title"] == "Nova Test" and data["stopped"] is False

        status_resp = client.get("/status", headers=headers)
        assert status_resp.status_code == 200
        status_data = status_resp.json()
        assert status_data["desktop_online"] is True
        assert status_data["permissions"]["screen_capture"] is True
        assert status_data["permissions"]["input_control"] is True

        stop = client.post("/screen/stop", headers=headers)
        assert stop.status_code == 200 and stop.json()["stopped"] is True
        assert svc.screen_state.is_stopped is True
        assert client.get("/screen/live", headers=headers).json()["stopped"] is True

        resume = client.post("/screen/resume", headers=headers)
        assert resume.status_code == 200 and svc.screen_state.is_stopped is False

        unauth = client.get("/screen/live")
        assert unauth.status_code == 401


def test_google_login_updates_desktop_ui_after_callback(tmp_path: Path) -> None:
    """Login worker finishing in the background must switch the window out of MasukView."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtWidgets import QApplication
    from nova_desktop.ui.main_window import NovaMainWindow

    app = QApplication.instance() or QApplication([])
    svc = _make_services(tmp_path)
    svc.repo.session_mgr.session = {}
    svc.repo.pull_remote_tasks_to_local = lambda: 0  # type: ignore[method-assign]
    calls: list[int] = []

    def fake_login(timeout_seconds: int = 180):
        calls.append(timeout_seconds)
        svc.repo.session_mgr.session = {
            "access_token": "test-access-token",
            "refresh_token": "",
            "expires_at": time.time() + 3600,
            "user": {"id": "user-alvin-1", "user_metadata": {"full_name": "Alvin"}},
        }
        return svc.repo.session_mgr.session

    svc.repo.session_mgr.login_with_google_pkce = fake_login  # type: ignore[method-assign]
    win = NovaMainWindow(svc)
    win.show()
    app.processEvents()
    win._root_stack.setCurrentIndex(0)
    win._handle_google_login()
    deadline = time.time() + 3.0
    while win._root_stack.currentIndex() != 1 and time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert calls == [180]
    assert win._root_stack.currentIndex() == 1
    assert win._content_stack.currentIndex() == win._pages["beranda"]
    assert win.masuk_view.google_btn.isEnabled() is True
    assert win.masuk_view._status_lbl.isVisible() is False
    assert svc.repo.supabase._auth_token == "test-access-token"

    # Failure path reports the error back on the login screen and re-enables the button.
    def failing_login(timeout_seconds: int = 180):
        raise RuntimeError("OAuth error: access_denied")

    svc.repo.session_mgr.login_with_google_pkce = failing_login  # type: ignore[method-assign]
    win._root_stack.setCurrentIndex(0)
    win._handle_google_login()
    deadline = time.time() + 3.0
    while not win.masuk_view.google_btn.isEnabled() and time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert win._root_stack.currentIndex() == 0
    assert win.masuk_view.google_btn.isEnabled() is True
    assert "OAuth error: access_denied" in win.masuk_view._status_lbl.text()
    win._force_quit = True
    win.close()


@pytest.mark.asyncio
async def test_fast_intent_open_explorer_and_screen_access_approval(tmp_path: Path, monkeypatch) -> None:
    """Common desktop commands work without LLM and screen viewing always asks approval."""
    from nova_desktop.agent.intents import detect_fast_intent
    from nova_desktop.system.desktop_controller import DesktopController
    from nova_desktop.tools import files_tool

    svc = _make_services(tmp_path)
    popped: list[list[str]] = []
    monkeypatch.setattr(files_tool.subprocess, "Popen", lambda args, **kw: popped.append(list(args)))

    turn = await svc.agent_loop.run("tolong buka file explorer dong")
    assert turn.provider == "fast-intent"
    assert turn.pending_approvals == []
    assert popped and popped[-1][0] == "explorer"
    assert popped[-1][1] == str(Path.home().resolve())
    assert "File Explorer" in turn.reply

    turn_dl = await svc.agent_loop.run("buka folder Downloads")
    assert turn_dl.provider == "fast-intent" and popped[-1][0] == "explorer"
    assert Path(popped[-1][1]).name.lower() in ("downloads", Path.home().name.lower())

    # Screen viewing: when require_approval=True and screen permission revoked, creates a 1-hour approval request.
    svc.repo.local.set_pref("require_approval", True)
    svc.permissions.revoke("screen_capture")
    turn_screen = await svc.agent_loop.run("tolong lihat layar sekarang")
    assert turn_screen.provider == "fast-intent"
    assert len(turn_screen.pending_approvals) == 1
    ap = turn_screen.pending_approvals[0]
    assert ap["action_type"] == "screen_inspect" and ap["status"] == "pending"
    assert ap["payload"]["tool_name"] == "screen_inspect"
    assert "seluruh layar" in ap["payload"]["summary"].lower()
    assert "izin" in turn_screen.reply.lower()

    # Safe apps open immediately without blocking remote control behind approval.
    open_tool = svc.tools.get("screen_open")
    open_tool.controller = DesktopController(svc.screen_state, dry_run=True)  # type: ignore[attr-defined]
    turn_app = await svc.agent_loop.run("buka notepad")
    assert turn_app.pending_approvals == []
    assert "notepad" in turn_app.reply.lower()

    # Risky shell/script targets still require explicit 1-hour approval.
    turn_shell = await svc.agent_loop.run("buka powershell")
    assert len(turn_shell.pending_approvals) == 1
    assert turn_shell.pending_approvals[0]["action_type"] == "screen_open"
    assert "powershell" in turn_shell.pending_approvals[0]["payload"]["summary"].lower()
    # Screen viewing approval remains pending until approved.
    assert svc.repo.get_approval(ap["id"])["status"] == "pending"

    # Intent parser coverage & ambiguous commands fall through to the LLM.
    assert detect_fast_intent("buka file explorer") is None or detect_fast_intent("buka file explorer").tool_name == "files_open_explorer"
    assert detect_fast_intent("buka explorer").tool_name == "files_open_explorer"
    assert detect_fast_intent("buka file eksplorer").tool_name == "files_open_explorer"
    assert detect_fast_intent("buka file explorer di Downloads").arguments["path"].lower() == "downloads"
    assert detect_fast_intent("buka kalkulator").tool_name == "screen_open"
    assert detect_fast_intent("buka https://example.com").arguments["target"] == "https://example.com"
    assert detect_fast_intent("buka www.example.com").arguments["target"] == "https://www.example.com"
    assert detect_fast_intent("buka youtube").arguments["target"] == "https://www.youtube.com"
    assert detect_fast_intent("buka website youtube").arguments["target"] == "https://www.youtube.com"
    assert detect_fast_intent("buka situs detik.com").arguments["target"] == "https://detik.com"
    assert "browser" in detect_fast_intent("buka website youtube").approval_summary
    assert detect_fast_intent("buka notepad lalu ketik halo").tool_name == "screen_task"
    assert detect_fast_intent("buka notepad lalu ketik halo").arguments["mode"] == "act"
    assert detect_fast_intent("tunjukkan tombol simpan di layar").tool_name == "screen_task"
    assert detect_fast_intent("tunjukkan tombol simpan di layar").arguments["mode"] == "show"
    assert detect_fast_intent("kontrol layar: buka notepad").tool_name == "screen_task"
    assert detect_fast_intent("kontrol layar: buka notepad").arguments["instruction"] == "buka notepad"
    assert detect_fast_intent("cek layar").tool_name == "screen_inspect"
    assert detect_fast_intent("apa yang ada di layar?").tool_name == "screen_inspect"
    assert detect_fast_intent("buka tugas") is None
    assert detect_fast_intent("buka email") is None
    assert detect_fast_intent("apa kabar?") is None


def test_files_open_explorer_handles_missing_path_and_aliases(tmp_path: Path, monkeypatch) -> None:
    from nova_desktop.tools.files_tool import FilesOpenExplorerTool, resolve_explorer_target

    calls: list[list[str]] = []
    monkeypatch.setattr("nova_desktop.tools.files_tool.subprocess.Popen", lambda args, **kw: calls.append(list(args)))
    tool = FilesOpenExplorerTool()
    params = tool.parameters
    assert "path" not in params.get("required", [])

    res = asyncio.run(tool.execute({}, user_id="u"))
    assert res["ok"] is True and res["opened"] == str(Path.home().resolve())
    assert calls[-1][0] == "explorer" and calls[-1][1] == str(Path.home().resolve())

    res_dir = asyncio.run(tool.execute({"path": str(tmp_path)}, user_id="u"))
    assert res_dir["ok"] is True and res_dir["kind"] == "folder"
    assert calls[-1] == ["explorer", str(tmp_path.resolve())]

    sample = tmp_path / "laporan.txt"
    sample.write_text("isi", encoding="utf-8")
    res_file = asyncio.run(tool.execute({"path": str(sample)}, user_id="u"))
    assert res_file["ok"] is True and res_file["kind"] == "file"
    assert calls[-1] == ["explorer", "/select,", str(sample.resolve())]

    downloads = Path.home() / "Downloads"
    if downloads.exists():
        assert resolve_explorer_target("unduhan") == downloads.resolve()
        res_alias = asyncio.run(tool.execute({"path": "unduhan"}, user_id="u"))
        assert res_alias["ok"] is True and calls[-1][1] == str(downloads.resolve())
    res_missing = asyncio.run(tool.execute({"path": "folder-yang-tidak-ada-xyz-123"}, user_id="u"))
    assert res_missing["ok"] is False


def test_open_target_aliases(monkeypatch) -> None:
    from nova_desktop.system import desktop_controller as dc

    pops: list[list[str]] = []
    urls: list[str] = []
    monkeypatch.setattr(dc.subprocess, "Popen", lambda args, **kw: pops.append(list(args)))
    monkeypatch.setattr(dc.webbrowser, "open", lambda url: urls.append(url) or True)

    assert dc.open_target("file explorer") is True
    assert pops[-1][0] == "explorer" and pops[-1][1] == str(Path.home())
    assert dc.open_target("kalkulator") is True
    assert pops[-1] == ["cmd", "/c", "start", "", "calc"]
    assert dc.open_target("pengaturan") is True
    assert pops[-1][-1] == "ms-settings:"
    assert dc.open_target("https://example.com") is True
    assert urls[-1] == "https://example.com"
    assert dc.open_target("") is False


@pytest.mark.asyncio
async def test_gemini_mode_uses_direct_gemini_without_ollama(tmp_path: Path, monkeypatch) -> None:
    """Mode 'gemini' calls Gemini API directly, bypassing server proxy/Ollama, with cloud fallback."""
    from nova_desktop.agent.llm import probe_gemini_key

    svc = _make_services(tmp_path, gemini_api_key="gem-key-test")
    svc.repo.local.set_pref("ai_brain_mode", "gemini")
    # Even while signed in, Gemini mode must use the direct Gemini key first (not server proxy).
    svc.repo.session_mgr.session = {"access_token": "tok", "user": {"id": "user-alvin-1"}}
    svc.llm._call_server_proxy_chat = AsyncMock(side_effect=AssertionError("proxy must not be used when direct Gemini works"))  # type: ignore[method-assign]
    svc.llm._call_ollama = AsyncMock(side_effect=AssertionError("Ollama must never run in gemini mode"))  # type: ignore[method-assign]
    seen: list[str] = []

    def fake_gemini(**kwargs):
        seen.append(kwargs["api_key"])
        return LLMResponse(text="Halo dari Gemini API.", provider="gemini", model=svc.settings.gemini_model)

    svc.llm._call_gemini_sync = fake_gemini  # type: ignore[method-assign]
    resp = await svc.llm.chat_with_tools(system_prompt="Nova", messages=[{"role": "user", "content": "Halo"}], tools_schema=[])
    assert resp.provider == "gemini" and "Gemini API" in resp.text
    assert seen == ["gem-key-test"]
    assert svc.settings.gemini_model == "gemini-3.5-flash-lite"

    # Direct Gemini fails → fallback to server ai-proxy forced to Gemini, still no Ollama.
    def boom(**_kwargs):
        raise RuntimeError("API key not valid")

    svc.llm._call_gemini_sync = boom  # type: ignore[method-assign]
    svc.llm._call_server_proxy_chat = AsyncMock(  # type: ignore[method-assign]
        return_value=LLMResponse(text="Via proxy Gemini", provider="gemini", model="gemini-2.5-flash")
    )
    resp2 = await svc.llm.chat_with_tools(system_prompt="Nova", messages=[{"role": "user", "content": "Halo"}], tools_schema=[])
    assert resp2.provider == "gemini"
    _args, kwargs = svc.llm._call_server_proxy_chat.call_args
    assert kwargs["preferred_provider"] == "gemini"

    # Both cloud routes fail → clear offline message, still no Ollama.
    svc.llm._call_server_proxy_chat = AsyncMock(side_effect=RuntimeError("offline"))  # type: ignore[method-assign]
    resp3 = await svc.llm.chat_with_tools(system_prompt="Nova", messages=[{"role": "user", "content": "Halo"}], tools_schema=[])
    assert resp3.provider == "offline" and "Gemini API" in resp3.text
    assert svc.llm._call_ollama.await_count == 0

    ok, msg = probe_gemini_key("")
    assert ok is False and "kosong" in msg.lower()


def test_ai_keys_dialog_exposes_gemini_mode_and_saves_key(tmp_path: Path, monkeypatch) -> None:
    """Settings dialog offers Gemini API mode + key field; saving persists mode & secret."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtWidgets import QApplication
    from nova_desktop.ui.main_window import NovaMainWindow
    from nova_desktop.ui.theme import build_palette
    from nova_desktop.ui.views.pengaturan_view import AIKeysDialog

    app = QApplication.instance() or QApplication([])
    svc = _make_services(tmp_path)
    dlg = AIKeysDialog(svc.settings, svc.repo.local.all_prefs(), build_palette("dark", "Medium"))
    idx = dlg.brain_mode.findData("gemini")
    assert idx >= 0
    dlg.brain_mode.setCurrentIndex(idx)
    assert dlg.gemini_key.echoMode() == dlg.gemini_key.EchoMode.Password
    assert dlg.gemini_key.placeholderText()
    assert dlg.width() > 0
    dlg.close()

    (tmp_path / "save").mkdir(exist_ok=True)
    svc2 = _make_services(tmp_path / "save")
    win = NovaMainWindow(svc2)
    try:
        win._save_ai_keys(
            {
                "ai_brain_mode": "gemini",
                "ai_ollama_model": "qwen2.5:3b",
                "ai_monthly_limit_usd": "5.0",
                "gemini_api_key": "AQ.test-key-123",
            }
        )
        assert svc2.repo.local.get_pref("ai_brain_mode") == "gemini"
        assert svc2.settings.get_secret("gemini_api_key") == "AQ.test-key-123"
        assert os.environ.get("GEMINI_API_KEY") == "AQ.test-key-123"
        # Blank key field on a later save must not wipe the stored key.
        win._save_ai_keys(
            {
                "ai_brain_mode": "gemini",
                "ai_ollama_model": "qwen2.5:3b",
                "ai_monthly_limit_usd": "5.0",
                "gemini_api_key": "",
            }
        )
        assert svc2.settings.get_secret("gemini_api_key") == "AQ.test-key-123"
    finally:
        os.environ.pop("GEMINI_API_KEY", None)
        win._force_quit = True
        win.close()


def test_double_escape_triggers_emergency_stop() -> None:
    """Local zero-latency kill switch: pressing Esc twice quickly stops Nova; Ctrl+Esc does not count."""
    events: list[str] = []
    cd = ChordDetector(
        on_toggle_listen=lambda: events.append("listen"),
        on_emergency_stop=lambda: events.append("stop"),
    )
    # Ctrl+Esc (combo variant without Alt) must not arm or trigger double-Esc.
    cd.handle_key(VK_CONTROL, True)
    cd.handle_key(VK_ESCAPE, True)
    cd.handle_key(VK_ESCAPE, False)
    cd.handle_key(VK_CONTROL, False)
    assert events == []
    # First plain Esc only arms the kill switch.
    cd.handle_key(VK_ESCAPE, True)
    cd.handle_key(VK_ESCAPE, False)
    assert events == []
    # Second plain Esc within 0.6s triggers emergency stop.
    cd.handle_key(VK_ESCAPE, True)
    cd.handle_key(VK_ESCAPE, False)
    assert events == ["stop"]


@pytest.mark.asyncio
async def test_chain_and_show_intents_queue_screen_task(tmp_path: Path) -> None:
    """Chained commands and 'tunjukkan' requests become one approved screen_task plan when require_approval=True."""
    svc = _make_services(tmp_path)
    svc.repo.local.set_pref("require_approval", True)
    turn = await svc.agent_loop.run("buka notepad lalu ketik halo")
    assert turn.provider == "fast-intent"
    assert len(turn.pending_approvals) == 1
    ap = turn.pending_approvals[0]
    assert ap["action_type"] == "screen_task" and ap["status"] == "pending"
    assert ap["payload"]["arguments"]["mode"] == "act"
    assert "notepad lalu ketik halo" in ap["payload"]["arguments"]["instruction"]
    assert "izin" in turn.reply.lower()

    turn_show = await svc.agent_loop.run("tunjukkan tombol simpan di layar")
    assert turn_show.provider == "fast-intent" and len(turn_show.pending_approvals) == 1
    ap_show = turn_show.pending_approvals[0]
    assert ap_show["action_type"] == "screen_task"
    assert ap_show["payload"]["arguments"]["mode"] == "show"
    assert "tanpa klik" in ap_show["payload"]["summary"].lower()


@pytest.mark.asyncio
async def test_screen_task_tool_closed_loop_and_show_mode(tmp_path: Path, monkeypatch) -> None:
    """ScreenTaskTool runs structured actions closed-loop (dry-run) and gates on permissions."""
    from nova_desktop.tools.screen_tool import ScreenTaskTool

    state = ScreenControllerState()
    perms = PermissionStore(LocalStore(db_path=tmp_path / "perm.db"))
    perms.local.set_pref("screen_task_step_delay_ms", 0)
    ctrl = DesktopController(state, dry_run=True, permissions=perms)
    glides: list[tuple[int, int, str]] = []
    ctrl.on_cursor_glide = lambda px, py, label, dur: glides.append((px, py, label))

    class _FakeLLM:
        def __init__(self, decisions: list[dict]) -> None:
            self.decisions = list(decisions)
            self.calls = 0

        async def propose_screen_action(self, png_bytes: bytes, prompt: str) -> dict:
            assert "TUGAS ALVIN" in prompt
            self.calls += 1
            return self.decisions.pop(0)

    fake = _FakeLLM(
        [
            {"action": "hotkey", "keys": "win", "thought": "Buka Start Menu", "label": "Buka Start"},
            {"action": "type", "text": "notepad", "label": "Ketik notepad"},
            {"action": "click", "x": 500, "y": 500, "label": "Klik hasil Notepad"},
            {"action": "done", "message": "Notepad sudah dibuka."},
        ]
    )
    tool = ScreenTaskTool(controller=ctrl, llm=fake, state=state, permission_store=perms)  # type: ignore[arg-type]
    perms.revoke("screen_capture")
    perms.revoke("input_control")
    denied = await tool.execute({"instruction": "buka notepad lalu ketik notepad", "max_steps": 6}, user_id="u")
    assert denied["ok"] is False and denied["needs_permission"] == "screen_capture"
    perms.grant("screen_capture")
    denied_input = await tool.execute({"instruction": "buka notepad", "max_steps": 6}, user_id="u")
    assert denied_input["ok"] is False and denied_input["needs_permission"] == "input_control"

    perms.grant("input_control")
    monkeypatch.setattr("nova_desktop.system.screen_agent.capture_primary_screen_png", lambda max_width=1280: b"png")
    monkeypatch.setattr("nova_desktop.system.screen_agent.is_uac_prompt_active", lambda: False)
    result = await tool.execute({"instruction": "buka notepad lalu ketik notepad", "max_steps": 6}, user_id="u")
    assert result["ok"] is True and result["finished"] is True
    assert result["message"] == "Notepad sudah dibuka."
    assert [s["action"] for s in result["steps"]] == ["hotkey", "type", "click", "done"]
    assert all(s["ok"] for s in result["steps"])
    assert fake.calls == 4 and glides and glides[-1][2] == "Klik hasil Notepad"

    # Show-only mode annotates without input actions and forwards boxes to the overlay callback.
    annotations: list[tuple[list, str]] = []
    ctrl2 = DesktopController(state, dry_run=True, permissions=perms)
    ctrl2.on_annotate = lambda boxes, label: annotations.append((boxes, label))
    show_llm = _FakeLLM(
        [
            {"action": "annotate", "box_2d": [100, 200, 300, 400], "label": "Tombol Simpan"},
        ]
    )
    show_tool = ScreenTaskTool(controller=ctrl2, llm=show_llm, state=state, permission_store=perms)  # type: ignore[arg-type]
    show_res = await show_tool.execute({"instruction": "tunjukkan tombol simpan", "mode": "show"}, user_id="u")
    assert show_res["ok"] is True and show_res["finished"] is True and show_res["show_only"] is True
    assert [s["action"] for s in show_res["steps"]] == ["annotate"]
    assert annotations and annotations[-1][0][0]["box_2d"] == [100, 200, 300, 400]
    assert annotations[-1][1] == "Tombol Simpan"

    # show-only never executes click/type actions; it tells the model to annotate instead.
    guard_llm = _FakeLLM(
        [
            {"action": "click", "x": 100, "y": 100, "label": "Harusnya tidak diklik"},
            {"action": "annotate", "box_2d": [10, 10, 100, 100], "label": "Tombol Target"},
        ]
    )
    ctrl3 = DesktopController(state, dry_run=True, permissions=perms)
    clicks: list[tuple[int, int]] = []
    ctrl3.on_cursor_click = lambda px, py, button: clicks.append((px, py))
    guard_tool = ScreenTaskTool(controller=ctrl3, llm=guard_llm, state=state, permission_store=perms)  # type: ignore[arg-type]
    guard_res = await guard_tool.execute(
        {"instruction": "tunjukkan tombol simpan", "mode": "show", "max_steps": 4}, user_id="u"
    )
    assert clicks == []
    assert guard_res["ok"] is True
    assert guard_res["steps"][0]["ok"] is False  # click was ignored in show mode
    assert guard_res["steps"][1]["action"] == "annotate"

    # Emergency stop blocks screen tasks immediately.
    state.trigger_stop()
    stopped = await tool.execute({"instruction": "buka notepad", "max_steps": 3}, user_id="u")
    assert stopped["ok"] is False and stopped["stopped"] is True


@pytest.mark.asyncio
async def test_approval_grants_screen_permission_once(tmp_path: Path) -> None:
    """When require_approval is enabled and screen access is revoked, approving grants it persistently."""
    svc = _make_services(tmp_path)
    svc.repo.local.set_pref("require_approval", True)
    svc.permissions.revoke("screen_capture")
    assert svc.permissions.is_granted("screen_capture") is False
    turn = await svc.agent_loop.run("tolong lihat layar sekarang")
    assert len(turn.pending_approvals) == 1
    ap = turn.pending_approvals[0]
    assert ap["action_type"] == "screen_inspect"
    assert "seluruh layar" in ap["payload"]["summary"].lower()

    inspect = svc.tools.get("screen_inspect")
    during: dict[str, bool] = {}

    async def fake_exec(args, *, user_id):
        during["granted"] = svc.permissions.is_granted("screen_capture")
        return {"ok": True, "window_title": "Editor", "description": "Layar berisi editor kode."}

    inspect.execute = fake_exec  # type: ignore[method-assign]
    decided = svc.repo.decide_approval(ap["id"], "approved")
    assert decided and decided["status"] == "approved"
    res = await svc.agent_loop.execute_approved_action(ap["id"])
    assert res["ok"] is True and during["granted"] is True
    assert svc.permissions.is_granted("screen_capture") is True
    assert inspect.requires_approval({}) is False

    turn2 = await svc.agent_loop.run("cek layar")
    assert turn2.provider == "fast-intent" and turn2.pending_approvals == []
    assert "Menurut Nova Live View" in turn2.reply and "editor kode" in turn2.reply
    # After Alvin revokes it in Settings, screen reading asks permission again.
    svc.permissions.revoke("screen_capture")
    assert inspect.requires_approval({}) is True
    turn3 = await svc.agent_loop.run("cek layar")
    assert len(turn3.pending_approvals) == 1


def test_permission_prefs_uac_status_and_annotation_ui(tmp_path: Path) -> None:
    """Settings permission toggles, UAC Pill status, and annotation overlay wiring work offscreen."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtWidgets import QApplication
    from nova_desktop.ui.main_window import NovaMainWindow

    app = QApplication.instance() or QApplication([])
    svc = _make_services(tmp_path)
    win = NovaMainWindow(svc)
    win.show()
    win._enter_workspace()
    win.refresh_all_views()
    app.processEvents()
    assert win.pengaturan_view._perm_screen_switch.isChecked() is True
    assert win.pengaturan_view._perm_input_switch.isChecked() is True
    assert win.pengaturan_view._perm_mic_switch.isChecked() is True
    assert win.pengaturan_view._approval_switch.isChecked() is False

    win._on_pref_changed("require_approval", True)
    assert svc.repo.local.get_pref("require_approval") is True
    win._on_pref_changed("perm_screen_capture", True)
    assert svc.permissions.is_granted("screen_capture") is True
    assert svc.repo.local.get_pref("perm_screen_capture") is True
    assert svc.tools.get("screen_inspect").requires_approval({}) is False
    win._on_pref_changed("perm_screen_capture", False)
    assert svc.permissions.is_granted("screen_capture") is False
    assert svc.tools.get("screen_inspect").requires_approval({}) is True
    win._on_pref_changed("perm_input_control", True)
    assert svc.permissions.is_granted("input_control") is True

    # Full desktop access button restores unrestricted execution cleanly.
    win.pengaturan_view._grant_full_desktop_access()
    assert svc.repo.local.get_pref("require_approval") is False
    assert svc.permissions.is_granted("screen_capture") is True
    assert svc.permissions.is_granted("input_control") is True

    # UAC status switches Pill to the amber warning state and back when cleared.
    win._on_pref_changed("ai_live_view_enabled", False)  # keep the test from spawning real screen captures
    win._on_controller_status("uac", "Windows minta izin, cek laptop ya.")
    app.processEvents()
    assert win._pill_uac is True and win.pill._state == "uac"
    win._on_controller_status("control", "Melanjutkan tugas layar")
    app.processEvents()
    assert win._pill_uac is False

    # Annotation boxes are forwarded to the cursor overlay and can be cleared.
    win._on_cursor_annotate([{"box_2d": [100, 200, 300, 400], "label": "Tombol"}], "Tombol Simpan")
    app.processEvents()
    assert len(win.cursor_overlay._annotations) == 1
    assert win.cursor_overlay._annotation_label == "Tombol Simpan"
    win._on_cursor_annotate([], "")
    app.processEvents()
    assert win.cursor_overlay._annotations == []
    win.cursor_overlay.hide_cursor()
    win._force_quit = True
    win.close()
