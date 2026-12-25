from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from nova_desktop.agent.approval import ApprovalGate
from nova_desktop.agent.loop import NovaAgentLoop
from nova_desktop.db.local_store import LocalStore
from nova_desktop.db.repositories import NovaRepository
from nova_desktop.jobs.mobile_live import MobileWorker


@pytest.mark.asyncio
@pytest.mark.parametrize("decision", ["approved", "rejected", "tampered", "lost_claim"])
async def test_live_phone_job(tmp_path, decision):
    uid, jid = str(uuid4()), str(uuid4())
    local = LocalStore(tmp_path / "live.db")
    local.set_pref("require_approval", True)
    repo = NovaRepository(local=local, supabase=Mock(), session_mgr=Mock(user_id=uid,is_signed_in=True))
    tool = Mock()
    tool.name = "screen_open"
    tool.requires_approval.return_value = True
    tool.execute = AsyncMock(return_value={"ok": True, "message":"Notepad dibuka"})
    tools = Mock()
    tools.get.return_value = tool
    agent = NovaAgentLoop(repo=repo, llm=Mock(), tools=tools, approval_gate=ApprovalGate(repo))
    worker = MobileWorker(repo,agent)
    job = {"id":jid,"status":"queued","input":{"title":"Buka Notepad di laptop saya"}}

    async def rest(owner, token, table, params, patch=None):
        assert uid == owner
        if table == "approvals":
            rec = local.get_approval(params["id"][3:])
            rec["status"] = "approved" if decision=="tampered" else decision
            if decision=="tampered":
                rec["payload"]["summary"]="changed"
            return [rec]
        if not patch:
            return [job] if job["status"]=="queued" else []
        assert params["status"]=="eq."+job["status"]
        if decision=="lost_claim":
            return []
        job.update(patch)
        return [job]

    worker.request = rest
    await worker.tick(uid,"token")
    tool.execute.assert_not_awaited()
    if decision=="lost_claim":
        assert not local.list_approvals()
        return
    assert job["status"]=="running" and job["result"]["approval"]["id"]
    # Reconstruct worker to simulate a restart while waiting for a decision.
    worker = MobileWorker(repo,agent)
    worker.request = rest
    await worker.tick(uid,"token")
    await worker.tick(uid,"token")
    if decision=="approved":
        assert job["status"]=="done" and job["result"]["reply"]=="Notepad dibuka"
        tool.execute.assert_awaited_once()
    else:
        assert job["status"]==("cancelled" if decision=="rejected" else "failed")
        tool.execute.assert_not_awaited()
    with pytest.raises(PermissionError):
        worker.check_owner("different-account")
