"""Domain models matching Supabase schema and API contracts."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional
from uuid import uuid4

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


class TaskCategory(str, Enum):
    KAMPUS = "kampus"
    KOMUNITAS = "komunitas"
    PROJECT = "project"


class TaskOrigin(str, Enum):
    GMAIL = "gmail"
    WHATSAPP = "whatsapp"
    DISCORD = "discord"
    MANUAL = "manual"


class TaskStatus(str, Enum):
    BARU = "baru"
    DIKERJAKAN = "dikerjakan"
    SELESAI = "selesai"
    DIABAIKAN = "diabaikan"


class CalendarStatus(str, Enum):
    NONE = "none"
    ASKED = "asked"
    ADDED = "added"
    DECLINED = "declined"


class ApprovalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TaskRecord(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    user_id: str = "local-alvin"
    title: str
    detail: Optional[str] = None
    category: TaskCategory = TaskCategory.PROJECT
    origin: TaskOrigin = TaskOrigin.MANUAL
    origin_ref: Optional[str] = None
    deadline: Optional[str] = None
    priority: int = 2
    status: TaskStatus = TaskStatus.BARU
    calendar_status: CalendarStatus = CalendarStatus.NONE
    calendar_event_id: Optional[str] = None
    dedupe_key: Optional[str] = None
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)


class ModeRecord(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    user_id: str = "local-alvin"
    name: str
    theme: str = "dark"
    dnd: bool = False
    playlist_url: Optional[str] = None
    allowed_notifications: list[str] = Field(default_factory=list)
    is_active: bool = False
    read_responses: bool = True
    created_at: str = Field(default_factory=utc_now_iso)


class ApprovalRecord(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    user_id: str = "local-alvin"
    action_type: str
    payload: dict[str, Any] = Field(default_factory=dict)
    status: ApprovalStatus = ApprovalStatus.PENDING
    expires_at: str = ""
    decided_at: Optional[str] = None
    created_at: str = Field(default_factory=utc_now_iso)


class JobRecord(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    user_id: str = "local-alvin"
    kind: str
    input: dict[str, Any] = Field(default_factory=dict)
    status: JobStatus = JobStatus.QUEUED
    result: Optional[dict[str, Any]] = None
    error: Optional[str] = None
    created_at: str = Field(default_factory=utc_now_iso)
    finished_at: Optional[str] = None


class NotificationRecord(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    user_id: str = "local-alvin"
    title: str
    body: str
    level: str = "normal"
    related_task: Optional[str] = None
    read_at: Optional[str] = None
    created_at: str = Field(default_factory=utc_now_iso)


class SummaryRecord(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    user_id: str = "local-alvin"
    origin: TaskOrigin = TaskOrigin.MANUAL
    summary_date: str
    short_text: str
    created_at: str = Field(default_factory=utc_now_iso)
