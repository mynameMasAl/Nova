"""Local SQLite persistence and offline cache for Nova Desktop."""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator, Optional
from uuid import uuid4

from ..config import DATA_DIR

DEFAULT_MODES = [
    {
        "name": "Fokus belajar",
        "theme": "dark",
        "dnd": True,
        "playlist_url": "https://music.youtube.com/search?q=fokus+malam",
        "allowed_notifications": ["kampus"],
        "is_active": True,
        "read_responses": False,
        "icon": "moon",
        "playlist_label": "YouTube Music · Fokus malam",
        "notif_label": "Jangan ganggu aktif",
    },
    {
        "name": "Kerja",
        "theme": "dark",
        "dnd": True,
        "playlist_url": "https://music.youtube.com/search?q=playlist+kerja",
        "allowed_notifications": ["kampus", "project"],
        "is_active": False,
        "read_responses": False,
        "icon": "monitor",
        "playlist_label": "YouTube Music · Playlist kerja",
        "notif_label": "Hanya rapat dan tenggat",
    },
    {
        "name": "Santai",
        "theme": "light",
        "dnd": False,
        "playlist_url": "https://music.youtube.com/search?q=santai+sore",
        "allowed_notifications": ["kampus", "komunitas", "project"],
        "is_active": False,
        "read_responses": True,
        "icon": "sun",
        "playlist_label": "YouTube Music · Santai sore",
        "notif_label": "Semua notifikasi",
    },
    {
        "name": "Tidur",
        "theme": "dark",
        "dnd": True,
        "playlist_url": "https://music.youtube.com/search?q=suara+hujan",
        "allowed_notifications": [],
        "is_active": False,
        "read_responses": False,
        "icon": "clock",
        "playlist_label": "Suara hujan · 45 menit",
        "notif_label": "Hanya alarm penting",
    },
]

DEFAULT_PREFS: dict[str, Any] = {
    "theme": "dark",
    "glass_effect": "Medium",
    "notifications_mode": "Hanya yang penting",
    "voice_language": "Otomatis · Indonesia / Inggris",
    "require_approval": False,
    "prevent_sleep": True,
    "pill_visible": True,
    "pill_shortcut": "Ctrl+Alt+Spasi",
    "pill_size": "Sedang",
    "pill_position_label": "Tengah atas · bisa diseret",
    "pill_x": None,
    "pill_y": None,
    "pill_auto_shrink": False,
    "pill_style": "Lengkap",
    "pill_accent": "Elektrik",
    "pill_opacity": 1.0,
    "pill_always_on_top": True,
    "pill_over_fullscreen": False,
    "nova_cursor_enabled": True,
    "auto_start_windows": False,
    # Izin dalam aplikasi (akses penuh aktif sesuai permintaan Alvin; UAC OS tetap dijaga)
    "perm_microphone": True,
    "perm_screen_capture": True,
    "perm_input_control": True,
    "screen_task_max_steps": 15,
    "screen_task_step_delay_ms": 500,
    "ai_provider_model": "deepseek-chat",
    "ai_auto_fallback": True,
    "ai_monthly_limit_usd": 5.0,
    "ai_spent_usd": 0.0,
    "ai_live_view_enabled": False,
    "gmail_last_history_id": "",
}


class LocalStore:
    """Thread-safe SQLite store mirroring Supabase tables and desktop UI preferences."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.db_path = db_path or (DATA_DIR / "nova_state.db")
        self._lock = threading.RLock()
        self._init_schema()
        self._seed_defaults()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                create table if not exists kv_prefs (
                    key text primary key,
                    value text not null
                );
                create table if not exists tasks (
                    id text primary key,
                    user_id text not null,
                    title text not null,
                    detail text,
                    category text not null,
                    origin text not null,
                    origin_ref text,
                    deadline text,
                    priority integer not null default 2,
                    status text not null default 'baru',
                    calendar_status text not null default 'none',
                    dedupe_key text,
                    created_at text not null,
                    updated_at text not null
                );
                create unique index if not exists idx_tasks_dedupe on tasks(user_id, dedupe_key) where dedupe_key is not null;

                create table if not exists modes (
                    id text primary key,
                    user_id text not null,
                    name text not null,
                    theme text not null default 'dark',
                    dnd integer not null default 0,
                    playlist_url text,
                    allowed_notifications text not null default '[]',
                    is_active integer not null default 0,
                    read_responses integer not null default 1,
                    extra_json text not null default '{}',
                    created_at text not null
                );

                create table if not exists approvals (
                    id text primary key,
                    user_id text not null,
                    action_type text not null,
                    payload text not null,
                    status text not null default 'pending',
                    expires_at text not null,
                    decided_at text,
                    created_at text not null
                );

                create table if not exists jobs (
                    id text primary key,
                    user_id text not null,
                    kind text not null,
                    input text not null,
                    status text not null default 'queued',
                    progress integer not null default 0,
                    progress_label text not null default 'Menunggu',
                    result text,
                    error text,
                    created_at text not null,
                    finished_at text
                );

                create table if not exists summaries (
                    id text primary key,
                    user_id text not null,
                    origin text not null,
                    summary_date text not null,
                    short_text text not null,
                    created_at text not null
                );

                create table if not exists notifications (
                    id text primary key,
                    user_id text not null,
                    title text not null,
                    body text not null,
                    level text not null default 'normal',
                    related_task text,
                    read_at text,
                    created_at text not null
                );

                create table if not exists command_log (
                    id integer primary key autoincrement,
                    user_id text not null,
                    command text not null,
                    result text,
                    created_at text not null
                );

                create table if not exists chat_messages (
                    id integer primary key autoincrement,
                    user_id text not null,
                    role text not null,
                    content text not null,
                    created_at text not null
                );
                """
            )

    def _seed_defaults(self) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connect() as conn:
            for k, v in DEFAULT_PREFS.items():
                conn.execute(
                    "insert or ignore into kv_prefs(key, value) values (?, ?)",
                    (k, json.dumps(v)),
                )
            # One-time migration for upgrading users whose existing DB kept older restrictive defaults.
            migrated = conn.execute(
                "select value from kv_prefs where key = 'prefs_v4_full_access_migrated'"
            ).fetchone()
            if not migrated:
                for mk, mv in (
                    ("require_approval", False),
                    ("perm_microphone", True),
                    ("perm_screen_capture", True),
                    ("perm_input_control", True),
                    ("ai_live_view_enabled", False),
                    ("ai_brain_mode", "auto"),
                    ("pill_auto_shrink", False),
                    ("prefs_v4_full_access_migrated", True),
                ):
                    conn.execute(
                        "insert into kv_prefs(key, value) values (?, ?) "
                        "on conflict(key) do update set value = excluded.value",
                        (mk, json.dumps(mv)),
                    )
            count = conn.execute("select count(*) from modes").fetchone()[0]
            if count == 0:
                for m in DEFAULT_MODES:
                    extra = {
                        "icon": m["icon"],
                        "playlist_label": m["playlist_label"],
                        "notif_label": m["notif_label"],
                    }
                    conn.execute(
                        """
                        insert into modes(id, user_id, name, theme, dnd, playlist_url,
                                          allowed_notifications, is_active, read_responses,
                                          extra_json, created_at)
                        values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            str(uuid4()),
                            "local-alvin",
                            m["name"],
                            m["theme"],
                            1 if m["dnd"] else 0,
                            m["playlist_url"],
                            json.dumps(m["allowed_notifications"]),
                            1 if m["is_active"] else 0,
                            1 if m["read_responses"] else 0,
                            json.dumps(extra),
                            now,
                        ),
                    )

    def get_pref(self, key: str, default: Any = None) -> Any:
        with self._lock, self._connect() as conn:
            row = conn.execute("select value from kv_prefs where key=?", (key,)).fetchone()
            if not row:
                return DEFAULT_PREFS.get(key, default)
            return json.loads(row["value"])

    def set_pref(self, key: str, value: Any) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "insert into kv_prefs(key, value) values (?, ?) on conflict(key) do update set value=excluded.value",
                (key, json.dumps(value)),
            )

    def all_prefs(self) -> dict[str, Any]:
        result = dict(DEFAULT_PREFS)
        with self._lock, self._connect() as conn:
            for row in conn.execute("select key, value from kv_prefs"):
                result[row["key"]] = json.loads(row["value"])
        return result

    def list_tasks(self, user_id: Optional[str] = None) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if user_id:
                rows = conn.execute(
                    "select * from tasks where user_id in (?, 'local-alvin') order by priority asc, created_at desc",
                    (user_id,),
                ).fetchall()
            else:
                rows = conn.execute("select * from tasks order by priority asc, created_at desc").fetchall()
        return [dict(r) for r in rows]

    def upsert_task(self, task: dict[str, Any]) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        tid = task.get("id") or str(uuid4())
        user_id = task.get("user_id") or "local-alvin"
        dedupe = task.get("dedupe_key")
        with self._lock, self._connect() as conn:
            if dedupe:
                existing = conn.execute(
                    "select id from tasks where user_id=? and dedupe_key=?", (user_id, dedupe)
                ).fetchone()
                if existing:
                    tid = existing["id"]
            conn.execute(
                """
                insert into tasks(id, user_id, title, detail, category, origin, origin_ref,
                                  deadline, priority, status, calendar_status, dedupe_key,
                                  created_at, updated_at)
                values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                on conflict(id) do update set
                  title=excluded.title, detail=excluded.detail, category=excluded.category,
                  deadline=excluded.deadline, priority=excluded.priority, status=excluded.status,
                  calendar_status=excluded.calendar_status, updated_at=excluded.updated_at
                """,
                (
                    tid,
                    user_id,
                    task["title"],
                    task.get("detail"),
                    task.get("category", "project"),
                    task.get("origin", "manual"),
                    task.get("origin_ref"),
                    task.get("deadline"),
                    int(task.get("priority", 2)),
                    task.get("status", "baru"),
                    task.get("calendar_status", "none"),
                    dedupe,
                    task.get("created_at") or now,
                    now,
                ),
            )
            row = conn.execute("select * from tasks where id=?", (tid,)).fetchone()
        return dict(row)

    def list_modes(self) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("select * from modes order by created_at asc").fetchall()
        out = []
        for r in rows:
            item = dict(r)
            item["dnd"] = bool(item["dnd"])
            item["is_active"] = bool(item["is_active"])
            item["read_responses"] = bool(item["read_responses"])
            item["allowed_notifications"] = json.loads(item["allowed_notifications"] or "[]")
            extra = json.loads(item.pop("extra_json", "{}") or "{}")
            item.update(extra)
            out.append(item)
        return out

    def save_mode(self, mode: dict[str, Any]) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        mid = mode.get("id") or str(uuid4())
        extra = {
            "icon": mode.get("icon", "moon"),
            "playlist_label": mode.get("playlist_label") or mode.get("playlist_url") or "Tidak ada playlist",
            "notif_label": mode.get("notif_label") or ("Jangan ganggu aktif" if mode.get("dnd") else "Semua notifikasi"),
        }
        with self._lock, self._connect() as conn:
            if mode.get("is_active"):
                conn.execute("update modes set is_active=0")
            conn.execute(
                """
                insert into modes(id, user_id, name, theme, dnd, playlist_url,
                                  allowed_notifications, is_active, read_responses,
                                  extra_json, created_at)
                values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                on conflict(id) do update set
                  name=excluded.name, theme=excluded.theme, dnd=excluded.dnd,
                  playlist_url=excluded.playlist_url,
                  allowed_notifications=excluded.allowed_notifications,
                  is_active=excluded.is_active, read_responses=excluded.read_responses,
                  extra_json=excluded.extra_json
                """,
                (
                    mid,
                    mode.get("user_id", "local-alvin"),
                    mode["name"],
                    mode.get("theme", "dark"),
                    1 if mode.get("dnd") else 0,
                    mode.get("playlist_url"),
                    json.dumps(mode.get("allowed_notifications", [])),
                    1 if mode.get("is_active") else 0,
                    1 if mode.get("read_responses", True) else 0,
                    json.dumps(extra),
                    mode.get("created_at") or now,
                ),
            )
            row = conn.execute("select * from modes where id=?", (mid,)).fetchone()
        item = dict(row)
        item["dnd"] = bool(item["dnd"])
        item["is_active"] = bool(item["is_active"])
        item["read_responses"] = bool(item["read_responses"])
        item["allowed_notifications"] = json.loads(item["allowed_notifications"] or "[]")
        item.update(extra)
        return item

    def activate_mode(self, mode_id_or_name: str) -> Optional[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "select * from modes where id=? or lower(name)=lower(?)",
                (mode_id_or_name, mode_id_or_name),
            ).fetchone()
            if not row:
                return None
            conn.execute("update modes set is_active=0")
            conn.execute("update modes set is_active=1 where id=?", (row["id"],))
        modes = self.list_modes()
        for m in modes:
            if m["id"] == row["id"]:
                return m
        return None

    def create_approval(self, user_id: str, action_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        expires = now + timedelta(hours=1)
        aid = str(uuid4())
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                insert into approvals(id, user_id, action_type, payload, status, expires_at, created_at)
                values (?, ?, ?, ?, 'pending', ?, ?)
                """,
                (aid, user_id, action_type, json.dumps(payload), expires.isoformat(), now.isoformat()),
            )
            row = conn.execute("select * from approvals where id=?", (aid,)).fetchone()
        item = dict(row)
        item["payload"] = json.loads(item["payload"])
        return item

    def expire_stale_approvals(self) -> int:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "update approvals set status='expired' where status='pending' and expires_at < ?",
                (now,),
            )
            return cur.rowcount

    def list_approvals(self, status_filter: Optional[str] = None) -> list[dict[str, Any]]:
        self.expire_stale_approvals()
        with self._lock, self._connect() as conn:
            if status_filter:
                rows = conn.execute(
                    "select * from approvals where status=? order by created_at desc",
                    (status_filter,),
                ).fetchall()
            else:
                rows = conn.execute("select * from approvals order by created_at desc").fetchall()
        out = []
        for r in rows:
            item = dict(r)
            item["payload"] = json.loads(item["payload"])
            out.append(item)
        return out

    def get_approval(self, approval_id: str) -> Optional[dict[str, Any]]:
        self.expire_stale_approvals()
        with self._lock, self._connect() as conn:
            row = conn.execute("select * from approvals where id=?", (approval_id,)).fetchone()
        if not row:
            return None
        item = dict(row)
        item["payload"] = json.loads(item["payload"])
        return item

    def decide_approval(self, approval_id: str, decision: str) -> Optional[dict[str, Any]]:
        self.expire_stale_approvals()
        if decision not in ("approved", "rejected"):
            raise ValueError("Decision must be 'approved' or 'rejected'")
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connect() as conn:
            row = conn.execute("select * from approvals where id=?", (approval_id,)).fetchone()
            if not row:
                return None
            if row["status"] != "pending":
                item = dict(row)
                item["payload"] = json.loads(item["payload"])
                item["_conflict"] = True
                return item
            conn.execute(
                "update approvals set status=?, decided_at=? where id=?",
                (decision, now, approval_id),
            )
            updated = conn.execute("select * from approvals where id=?", (approval_id,)).fetchone()
        item = dict(updated)
        item["payload"] = json.loads(item["payload"])
        return item

    def create_job(self, user_id: str, kind: str, job_input: dict[str, Any]) -> dict[str, Any]:
        jid = str(uuid4())
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                insert into jobs(id, user_id, kind, input, status, progress, progress_label, created_at)
                values (?, ?, ?, ?, 'queued', 0, 'Dalam antrean', ?)
                """,
                (jid, user_id, kind, json.dumps(job_input), now),
            )
            row = conn.execute("select * from jobs where id=?", (jid,)).fetchone()
        item = dict(row)
        item["input"] = json.loads(item["input"])
        return item

    def update_job(
        self,
        job_id: str,
        *,
        status: Optional[str] = None,
        progress: Optional[int] = None,
        progress_label: Optional[str] = None,
        result: Optional[dict[str, Any]] = None,
        error: Optional[str] = None,
    ) -> Optional[dict[str, Any]]:
        now = datetime.now(timezone.utc).isoformat()
        fields: list[str] = []
        values: list[Any] = []
        if status is not None:
            fields.append("status=?")
            values.append(status)
            if status in ("done", "failed", "cancelled"):
                fields.append("finished_at=?")
                values.append(now)
        if progress is not None:
            fields.append("progress=?")
            values.append(progress)
        if progress_label is not None:
            fields.append("progress_label=?")
            values.append(progress_label)
        if result is not None:
            fields.append("result=?")
            values.append(json.dumps(result))
        if error is not None:
            fields.append("error=?")
            values.append(error)
        if not fields:
            return self.get_job(job_id)
        values.append(job_id)
        with self._lock, self._connect() as conn:
            conn.execute(f"update jobs set {', '.join(fields)} where id=?", values)
        return self.get_job(job_id)

    def get_job(self, job_id: str) -> Optional[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            row = conn.execute("select * from jobs where id=?", (job_id,)).fetchone()
        if not row:
            return None
        item = dict(row)
        item["input"] = json.loads(item["input"])
        if item["result"]:
            item["result"] = json.loads(item["result"])
        return item

    def list_jobs(self) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("select * from jobs order by created_at desc limit 50").fetchall()
        out = []
        for r in rows:
            item = dict(r)
            item["input"] = json.loads(item["input"])
            if item["result"]:
                item["result"] = json.loads(item["result"])
            out.append(item)
        return out

    def add_summary(self, user_id: str, origin: str, summary_date: str, short_text: str) -> dict[str, Any]:
        sid = str(uuid4())
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connect() as conn:
            conn.execute(
                "insert into summaries(id, user_id, origin, summary_date, short_text, created_at) values (?, ?, ?, ?, ?, ?)",
                (sid, user_id, origin, summary_date, short_text, now),
            )
            row = conn.execute("select * from summaries where id=?", (sid,)).fetchone()
        return dict(row)

    def list_summaries(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "select * from summaries order by created_at desc limit ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def prune_old_summaries(self, days: int = 30) -> int:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        with self._lock, self._connect() as conn:
            cur = conn.execute("delete from summaries where created_at < ?", (cutoff,))
            return cur.rowcount

    def add_notification(self, user_id: str, title: str, body: str, level: str = "normal") -> dict[str, Any]:
        nid = str(uuid4())
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connect() as conn:
            conn.execute(
                "insert into notifications(id, user_id, title, body, level, created_at) values (?, ?, ?, ?, ?, ?)",
                (nid, user_id, title, body, level, now),
            )
            row = conn.execute("select * from notifications where id=?", (nid,)).fetchone()
        return dict(row)

    def list_notifications(self, limit: int = 25) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "select * from notifications order by created_at desc limit ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def log_command(self, user_id: str, command: str, result: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connect() as conn:
            conn.execute(
                "insert into command_log(user_id, command, result, created_at) values (?, ?, ?, ?)",
                (user_id, command, result, now),
            )

    def list_command_logs(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "select * from command_log order by id desc limit ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def add_chat_message(self, user_id: str, role: str, content: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connect() as conn:
            conn.execute(
                "insert into chat_messages(user_id, role, content, created_at) values (?, ?, ?, ?)",
                (user_id, role, content, now),
            )

    def list_chat_messages(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "select role, content, created_at from chat_messages order by id desc limit ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in reversed(rows)]
