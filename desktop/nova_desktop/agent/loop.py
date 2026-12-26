"""Async Agent Loop orchestrating context, tools, approval gates, and audit logs."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Optional

from ..db.repositories import NovaRepository
from ..tools.base import ToolRegistry
from .approval import ApprovalGate, mobile_job
from .intents import detect_fast_intent
from .llm import LLMRouter
from .prompts import build_system_prompt

logger = logging.getLogger(__name__)
MAX_AGENT_TURNS = 8

_SCREEN_CAPTURE_TOOLS = {"screen_inspect", "screen_task"}
_INPUT_CONTROL_TOOLS = {
    "screen_task",
    "screen_click",
    "screen_move_cursor",
    "screen_type",
    "screen_key",
    "screen_scroll",
    "screen_drag",
    "screen_focus_window",
    "screen_open",
}


def tool_needs_approval(tool: Any, arguments: dict[str, Any], *, require_approval: bool = True) -> bool:
    """Static risk check, or a tool's dynamic permission check.

    When Alvin disables ``require_approval`` (full desktop access mode), Nova
    executes tool actions directly without pausing for confirmation cards.
    Even when ``require_approval`` is enabled, screen capture asks only ONCE.
    Windows UAC prompts and sensitive-window guards remain enforced inside tools.
    """
    if tool.name == "whatsapp_send_message":
        return True
    if not require_approval:
        return False
    checker = getattr(tool, "requires_approval", None)
    if callable(checker):
        try:
            return bool(checker(arguments))
        except Exception:
            pass
    if mobile_job.get() and tool.name in _SCREEN_CAPTURE_TOOLS:
        return True
    return ApprovalGate.requires_approval(tool.risk)


@dataclass
class AgentTurnResult:
    reply: str
    provider: str = "none"
    fallback_used: bool = False
    pending_approvals: list[dict[str, Any]] = field(default_factory=list)
    tool_events: list[dict[str, Any]] = field(default_factory=list)


class NovaAgentLoop:
    """Runs up to 8 reasoning/tool turns per user request with hard approval gating."""

    def __init__(
        self,
        *,
        repo: NovaRepository,
        llm: LLMRouter,
        tools: ToolRegistry,
        approval_gate: ApprovalGate,
        on_chunk: Optional[Callable[[str], Awaitable[None]]] = None,
    ) -> None:
        self.repo = repo
        self.llm = llm
        self.tools = tools
        self.approval_gate = approval_gate
        self.on_chunk = on_chunk

    async def run(self, user_text: str, user_id: Optional[str] = None) -> AgentTurnResult:
        uid = user_id or self.repo.active_user_id
        clean_text = user_text.strip()
        if not clean_text:
            return AgentTurnResult(reply="Pesan kosong.")

        self.repo.add_chat_message("user", clean_text)
        voice_decision = await self._try_voice_approval_decision(clean_text, uid)
        if voice_decision is not None:
            return voice_decision
        fast_result = await self._try_fast_intent(clean_text, uid)
        if fast_result is not None:
            return fast_result
        active_mode = self.repo.get_active_mode()
        history = self.repo.list_chat_messages(limit=20)
        # Guard against context overflow: keep newest messages within ~24k chars.
        selected_rev: list[dict[str, Any]] = []
        used_chars = 0
        for m in reversed(history):
            content = str(m.get("content") or "")
            if len(content) > 6000:
                content = content[:5997] + "..."
            if selected_rev and used_chars + len(content) > 24000:
                break
            selected_rev.append({"role": m["role"], "content": content})
            used_chars += len(content)
        messages: list[dict[str, Any]] = list(reversed(selected_rev))
        system_prompt = build_system_prompt(active_mode=active_mode)
        schemas = self.tools.json_schemas()

        pending_approvals: list[dict[str, Any]] = []
        tool_events: list[dict[str, Any]] = []
        last_provider = "none"
        fallback_used = False
        final_reply = ""

        for _step in range(MAX_AGENT_TURNS):
            resp = await self.llm.chat_with_tools(
                system_prompt=system_prompt,
                messages=messages,
                tools_schema=schemas,
            )
            last_provider = resp.provider
            fallback_used = fallback_used or resp.fallback_used

            if resp.text and self.on_chunk is not None:
                await self.on_chunk(resp.text)

            if not resp.tool_calls:
                final_reply = resp.text or "Selesai."
                break

            # Execute each requested tool or gate it behind Approvals.
            messages.append(
                {
                    "role": "assistant",
                    "content": resp.text or "Memanggil alat...",
                }
            )
            tool_outputs: list[str] = []
            for tc in resp.tool_calls:
                tool = self.tools.get(tc.name)
                if tool is None:
                    tool_outputs.append(f"[{tc.name}] Tool tidak dikenali.")
                    continue

                req_approval = bool(self.repo.local.get_pref("require_approval", False))
                if tool_needs_approval(tool, tc.arguments, require_approval=req_approval):
                    summary = tool.describe_action(tc.arguments)
                    approval = await self.approval_gate.request_approval(
                        user_id=uid,
                        action_type=tool.name,
                        summary=summary,
                        tool_name=tool.name,
                        arguments=tc.arguments,
                    )
                    pending_approvals.append(approval)
                    tool_events.append({"tool": tool.name, "status": "pending_approval", "approval_id": approval["id"]})
                    tool_outputs.append(
                        f"[{tool.name}] MENUNGGU PERSETUJUAN (id={approval['id']}): {summary}"
                    )
                    continue

                try:
                    output = await tool.execute(tc.arguments, user_id=uid)
                    failed = isinstance(output, dict) and output.get("ok") is False
                    tool_events.append({"tool": tool.name, "status": "error" if failed else "ok"})
                    tool_outputs.append(f"[{tool.name}] {json.dumps(output, ensure_ascii=False)}")
                except Exception as exc:
                    tool_events.append({"tool": tool.name, "status": "error", "error": str(exc)})
                    tool_outputs.append(f"[{tool.name}] ERROR: {exc}")

            messages.append({"role": "user", "content": "\n".join(tool_outputs)})

            if pending_approvals:
                summaries = "; ".join(a["payload"]["summary"] for a in pending_approvals)
                final_reply = (
                    f"{resp.text + ' ' if resp.text else ''}"
                    f"Menunggu persetujuanmu sebelum menjalankan: {summaries}"
                ).strip()
                break
        else:
            final_reply = final_reply or "Batas 8 langkah tercapai. Ada detail tambahan yang ingin dicek?"

        self.repo.add_chat_message("assistant", final_reply)
        self.repo.log_command(clean_text, final_reply[:500], user_id=uid)
        return AgentTurnResult(
            reply=final_reply,
            provider=last_provider,
            fallback_used=fallback_used,
            pending_approvals=pending_approvals,
            tool_events=tool_events,
        )

    async def _try_fast_intent(self, clean_text: str, uid: str) -> Optional[AgentTurnResult]:
        """Handle clear desktop commands deterministically before calling the LLM."""
        intent = detect_fast_intent(clean_text)
        if intent is None:
            return None
        tool = self.tools.get(intent.tool_name)
        if tool is None:
            return None
        pending: list[dict[str, Any]] = []
        events: list[dict[str, Any]] = []

        req_approval = bool(self.repo.local.get_pref("require_approval", False))
        if tool_needs_approval(tool, intent.arguments, require_approval=req_approval):
            summary = intent.approval_summary or tool.describe_action(intent.arguments)
            approval = await self.approval_gate.request_approval(
                user_id=uid,
                action_type=tool.name,
                summary=summary,
                tool_name=tool.name,
                arguments=intent.arguments,
            )
            pending.append(approval)
            events.append({"tool": tool.name, "status": "pending_approval", "approval_id": approval["id"]})
            final_reply = (
                f"Aku butuh izinmu dulu: {summary} "
                "Tekan Setujui di kartu Nova Pill atau layar Tugas (berlaku 1 jam)."
            )
        else:
            try:
                output = await tool.execute(intent.arguments, user_id=uid)
                ok = bool(output.get("ok", True)) if isinstance(output, dict) else True
                events.append({"tool": tool.name, "status": "ok" if ok else "error"})
                if not ok and isinstance(output, dict):
                    final_reply = str(output.get("message") or "Aku gagal melakukannya.")
                elif intent.kind == "explorer" and isinstance(output, dict) and output.get("opened"):
                    final_reply = f"File Explorer sudah kubuka di {output['opened']}."
                elif intent.kind == "open_target" and isinstance(output, dict) and output.get("target"):
                    final_reply = f"{output['target']} sudah kubuka di desktop."
                elif intent.kind == "close_target" and isinstance(output, dict):
                    final_reply = str(output.get("message") or f"{intent.arguments.get('target', 'Aplikasi')} sudah kututup.")
                elif intent.kind == "screen_inspect" and isinstance(output, dict) and output.get("description"):
                    final_reply = f"Menurut Nova Live View: {output['description']}"
                else:
                    final_reply = intent.reply or "Selesai."
            except Exception as exc:
                events.append({"tool": tool.name, "status": "error", "error": str(exc)})
                final_reply = f"Aku gagal menjalankan {tool.name}: {exc}"

        self.repo.add_chat_message("assistant", final_reply)
        self.repo.log_command(clean_text, final_reply[:500], user_id=uid)
        return AgentTurnResult(
            reply=final_reply,
            provider="fast-intent",
            pending_approvals=pending,
            tool_events=events,
        )

    async def _try_voice_approval_decision(self, clean_text: str, uid: str) -> Optional[AgentTurnResult]:
        """Allow saying 'setuju/setujui/terima/oke' or 'tolak/batal' to decide a pending approval."""
        import re
        norm = re.sub(r"[^a-z\s]", "", clean_text.lower()).strip()
        if not norm or len(norm.split()) > 3:
            return None
        approve_words = {
            "setuju", "setujui", "ya setuju", "oke setuju", "terima", "oke", "ok",
            "okay", "ya", "iya", "boleh", "lanjut", "lanjutkan", "jalankan", "acc", "approve", "gas",
        }
        reject_words = {
            "tolak", "batal", "batalkan", "tidak", "jangan", "enggak", "gak", "cancel", "reject",
        }
        decision = "approved" if norm in approve_words else ("rejected" if norm in reject_words else "")
        if not decision:
            return None
        pending = self.repo.list_approvals("pending")
        if not pending:
            return None
        ap = pending[0]
        aid = ap["id"]
        updated = self.repo.decide_approval(aid, decision)
        if not updated or updated.get("_conflict"):
            return None
        if decision == "approved":
            try:
                res = await self.execute_approved_action(aid)
                msg = str(res.get("message") or "Aksi yang kamu setujui sudah dijalankan.") if isinstance(res, dict) else f"Selesai: {res}"
            except Exception as exc:
                msg = f"Gagal menjalankan aksi yang disetujui: {exc}"
        else:
            msg = "Oke, aksi dibatalkan."
        self.repo.add_chat_message("assistant", msg)
        self.repo.log_command(clean_text, msg[:500], user_id=uid)
        return AgentTurnResult(
            reply=msg,
            provider="voice-approval",
            tool_events=[{"tool": str((ap.get("payload") or {}).get("tool_name") or "approval"), "status": decision}],
        )

    async def execute_approved_action(self, approval_id: str) -> dict[str, Any]:
        """Run a previously gated tool ONLY after verifying DB approval status and 1h TTL."""
        ok, rec, msg = self.approval_gate.verify_approved(approval_id)
        if not ok or rec is None:
            raise PermissionError(msg)
        payload = rec.get("payload") or {}
        remote_id = payload.get("mobile_job")
        if remote_id and rec["user_id"] != self.repo.active_user_id:
            raise PermissionError("Akun Nova sudah berubah.")
        tool_name = payload.get("tool_name", "")
        args = payload.get("arguments") or {}
        tool = self.tools.get(tool_name)
        if tool is None:
            raise ValueError(f"Tool '{tool_name}' tidak ditemukan.")
        # Granting this approval also records the matching in-app permission (once granted,
        # screen reading stays allowed until Alvin revokes it in Settings).
        permissions = getattr(self.tools, "permission_store", None)
        if permissions is not None:
            if tool_name in _SCREEN_CAPTURE_TOOLS:
                permissions.grant("screen_capture")
            if tool_name in _INPUT_CONTROL_TOOLS:
                permissions.grant("input_control")
        token = mobile_job.set(remote_id or "")
        try:
            result = await tool.execute(args, user_id=rec["user_id"])
            if remote_id:
                self.repo.local.set_pref("mobile_result:" + approval_id, {
                    "ok": result.get("ok", True) and result.get("finished", True),
                    "reply": str(result.get("description") or result.get("message")
                                 or result.get("target") or result.get("opened")
                                 or ("Aksi gagal." if result.get("ok") is False else "Aksi selesai."))[:1200],
                })
        except Exception:
            if remote_id:
                self.repo.local.set_pref("mobile_result:" + approval_id, {"ok": False, "reply": "Aksi gagal di laptop."})
            raise
        finally:
            mobile_job.reset(token)
        self.repo.log_command(f"approved:{tool_name}", json.dumps(result, ensure_ascii=False)[:500], user_id=rec["user_id"])
        return result
