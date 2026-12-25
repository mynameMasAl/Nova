"""Local provider usage & reset-window tracking for Nova Desktop.

Tracks real request/token counts per provider in ``LocalStore`` prefs and rolls
each bucket automatically at its reset interval. Server-side credit balances
from Google or DeepSeek are not returned by standard chat endpoints, so UI
labels clearly mark limits as local/reference estimates.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

DAY_HOURS = 24
MONTH_HOURS = 24 * 30

# Default reference limits shown in Settings -> Akun & koneksi -> Batas penggunaan.
DEFAULT_LIMITS: dict[str, dict[str, Any]] = {
    "gemini_live": {
        "label": "Gemini Live (WebRTC)",
        "unit": "sesi",
        "limit": 10,
        "reset_hours": DAY_HOURS,
        "note": "Kuota harian akun Google; saat 429 otomatis beralih ke Live Gratis.",
    },
    "gemini_flash": {
        "label": "Gemini 2.5 Flash (Cadangan & Vision)",
        "unit": "req",
        "limit": 250,
        "reset_hours": DAY_HOURS,
        "note": "Batas referensi free tier per 24 jam.",
    },
    "deepseek": {
        "label": "DeepSeek Chat (Utama · ai-proxy)",
        "unit": "USD",
        "limit": 5.0,
        "reset_hours": MONTH_HOURS,
        "note": "Batas anggaran bulanan lokal (bisa diubah di Layanan AI).",
    },
    "free_local": {
        "label": "Lokal & Gratis (Whisper · Edge TTS · UIA)",
        "unit": "panggilan",
        "limit": None,
        "reset_hours": DAY_HOURS,
        "note": "Gratis tanpa batas kuota (statistik direset tiap 24 jam).",
    },
    "groq": {
        "label": "Groq Free Tier (Opsional)",
        "unit": "req",
        "limit": 100,
        "reset_hours": DAY_HOURS,
        "note": "Referensi: 10 RPM / 100 RPD; Whisper 30 mnt/jam & 2 jam/hari.",
    },
}


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _format_remaining(reset_at: datetime, now: datetime) -> str:
    secs = max(0, int((reset_at - now).total_seconds()))
    days, rem = divmod(secs, 86400)
    hours, rem = divmod(rem, 3600)
    mins = rem // 60
    if days > 0:
        return f"{days} hari {hours} jam"
    if hours > 0:
        return f"{hours} jam {mins} mnt"
    return f"{max(1, mins)} mnt"


def _default_bucket(reset_hours: int, now: datetime) -> dict[str, Any]:
    return {
        "used": 0,
        "tokens_in": 0,
        "tokens_out": 0,
        "cost_usd": 0.0,
        "rate_limited": False,
        "reset_at": (now + timedelta(hours=reset_hours)).isoformat(),
    }


def load_usage_state(local: Any) -> dict[str, dict[str, Any]]:
    raw = local.get_pref("usage_quota_state", {}) if local is not None else {}
    state: dict[str, dict[str, Any]] = dict(raw) if isinstance(raw, dict) else {}
    now = _now_utc()
    dirty = False
    for key, meta in DEFAULT_LIMITS.items():
        bucket = state.get(key)
        if not isinstance(bucket, dict):
            state[key] = _default_bucket(meta["reset_hours"], now)
            dirty = True
            continue
        try:
            reset_at = datetime.fromisoformat(str(bucket.get("reset_at", "")).replace("Z", "+00:00"))
        except Exception:
            reset_at = now
        if now >= reset_at:
            state[key] = _default_bucket(meta["reset_hours"], now)
            dirty = True
    if dirty and local is not None:
        local.set_pref("usage_quota_state", state)
    return state


def record_usage(
    local: Any,
    provider_key: str,
    *,
    count: int = 1,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cost_usd: float = 0.0,
    rate_limited: bool = False,
) -> None:
    if local is None or provider_key not in DEFAULT_LIMITS:
        return
    state = load_usage_state(local)
    bucket = state[provider_key]
    bucket["used"] = int(bucket.get("used", 0)) + count
    bucket["tokens_in"] = int(bucket.get("tokens_in", 0)) + max(0, int(input_tokens))
    bucket["tokens_out"] = int(bucket.get("tokens_out", 0)) + max(0, int(output_tokens))
    bucket["cost_usd"] = round(float(bucket.get("cost_usd", 0.0)) + max(0.0, float(cost_usd)), 6)
    if rate_limited:
        bucket["rate_limited"] = True
    state[provider_key] = bucket
    local.set_pref("usage_quota_state", state)


def reset_usage_state(local: Any) -> dict[str, dict[str, Any]]:
    now = _now_utc()
    state = {key: _default_bucket(meta["reset_hours"], now) for key, meta in DEFAULT_LIMITS.items()}
    if local is not None:
        local.set_pref("usage_quota_state", state)
        local.set_pref("ai_spent_usd", 0.0)
    return state


def get_usage_snapshot(local: Any) -> list[dict[str, Any]]:
    now = _now_utc()
    state = load_usage_state(local)
    monthly_usd_limit = float(local.get_pref("ai_monthly_limit_usd", 5.0)) if local is not None else 5.0
    spent_usd_pref = float(local.get_pref("ai_spent_usd", 0.0)) if local is not None else 0.0
    rows: list[dict[str, Any]] = []
    for key, meta in DEFAULT_LIMITS.items():
        bucket = state[key]
        try:
            reset_at = datetime.fromisoformat(str(bucket["reset_at"]).replace("Z", "+00:00"))
        except Exception:
            reset_at = now + timedelta(hours=meta["reset_hours"])
        used_count = int(bucket.get("used", 0))
        cost_usd = max(float(bucket.get("cost_usd", 0.0)), spent_usd_pref if key == "deepseek" else 0.0)
        limit = monthly_usd_limit if key == "deepseek" else meta["limit"]
        if key == "deepseek":
            used_display = f"${cost_usd:.4f} / ${limit:.2f} ({used_count} req)"
            remaining_val = max(0.0, limit - cost_usd)
            remaining_display = f"Sisa ${remaining_val:.4f}"
            ratio = min(1.0, cost_usd / limit) if limit > 0 else 0.0
        elif limit is None:
            used_display = f"{used_count} panggilan hari ini"
            remaining_display = "Tanpa batas (Gratis)"
            ratio = 0.0
        else:
            rem = max(0, int(limit) - used_count)
            used_display = f"{used_count} / {int(limit)} {meta['unit']}"
            remaining_display = (
                "Terkena batas 429" if bucket.get("rate_limited") else f"Sisa {rem} {meta['unit']}"
            )
            ratio = min(1.0, used_count / float(limit)) if limit > 0 else 0.0
        reset_label = (
            "Tiap 30 hari" if meta["reset_hours"] == MONTH_HOURS else f"Tiap {meta['reset_hours']} jam"
        )
        rows.append(
            {
                "key": key,
                "label": meta["label"],
                "used_display": used_display,
                "remaining_display": remaining_display,
                "ratio": ratio,
                "rate_limited": bool(bucket.get("rate_limited")),
                "reset_every": reset_label,
                "reset_in": _format_remaining(reset_at, now),
                "note": meta["note"],
            }
        )
    return rows
