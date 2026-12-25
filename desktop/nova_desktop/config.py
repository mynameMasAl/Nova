"""Configuration, paths, and secure local credential storage for Nova Desktop."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Optional

from cryptography.fernet import Fernet
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

try:
    import keyring
except ImportError:  # pragma: no cover
    keyring = None  # type: ignore[assignment]

DESKTOP_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = Path(__file__).resolve().parent / "assets"
ICONS_DIR = ASSETS_DIR / "icons"
FONTS_DIR = ASSETS_DIR / "fonts"
DATA_DIR = DESKTOP_DIR / ".nova_data"
CACHE_DIR = DATA_DIR / "audio_cache"
PIPER_DIR = DATA_DIR / "models" / "piper"
BIN_DIR = DATA_DIR / "bin"
ALLOWED_SCRIPTS_DIR = DESKTOP_DIR / "scripts"
KEYRING_SERVICE = "NovaDesktopAssistant"


class NovaSettings(BaseSettings):
    """Runtime settings loaded from desktop/.env and environment variables."""

    model_config = SettingsConfigDict(
        env_file=(str(DESKTOP_DIR / ".env"), str(DESKTOP_DIR.parent / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    supabase_url: str = Field(default="https://yzjemjbwcbuyrwmnhpkk.supabase.co")
    supabase_publishable_key: str = Field(
        default="sb_publishable_ZhmbICGGoBmQYvK3CsfIqg_rmxOgRg7"
    )
    supabase_service_role_key: str = Field(default="")
    supabase_jwt_secret: str = Field(default="")
    allowed_user_id: str = Field(default="")

    gemini_api_key: str = Field(default="")
    gemini_model: str = Field(default="gemini-3.5-flash-lite")
    deepseek_api_key: str = Field(default="")
    deepseek_base_url: str = Field(default="https://api.deepseek.com")
    deepseek_model: str = Field(default="deepseek-chat")
    deepseek_pro_model: str = Field(default="deepseek-reasoner")
    deepseek_monthly_limit_usd: float = Field(default=5.0)
    auto_fallback_to_gemini: bool = Field(default=True)
    use_server_ai_proxy: bool = Field(default=True)
    ai_proxy_function: str = Field(default="ai-proxy")
    ollama_base_url: str = Field(default="http://127.0.0.1:11434/v1")
    ollama_model: str = Field(default="qwen2.5:3b")

    google_client_secrets_path: str = Field(default="")
    nova_token_encryption_key: str = Field(default="")

    discord_bot_token: str = Field(default="")
    discord_guild_ids: str = Field(default="")
    discord_channel_ids: str = Field(default="")

    whatsapp_api_token: str = Field(default="")
    whatsapp_phone_number_id: str = Field(default="")
    whatsapp_api_url: str = Field(default="")
    whatsapp_webhook_secret: str = Field(default="")
    whatsapp_priority_keywords: str = Field(default="Kampus, IF-A, Dosen")

    nova_server_host: str = Field(default="127.0.0.1")
    nova_server_port: int = Field(default=8787)
    nova_allowed_origins: str = Field(default="http://127.0.0.1:8787")
    nova_everything_cli: str = Field(default="es.exe")

    nova_whisper_model: str = Field(default="small")
    nova_whisper_compute_type: str = Field(default="int8")
    nova_tts_voice_id: str = Field(default="id-ID-ArdiNeural")
    nova_tts_voice_en: str = Field(default="en-US-AndrewNeural")
    nova_piper_model_path: str = Field(default="")
    piper_voice_id_path: str = Field(default="")
    piper_voice_en_path: str = Field(default="")

    def ensure_dirs(self) -> None:
        """Create local runtime directories and register local tool binaries."""
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        PIPER_DIR.mkdir(parents=True, exist_ok=True)
        BIN_DIR.mkdir(parents=True, exist_ok=True)
        ALLOWED_SCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
        bin_str = str(BIN_DIR)
        current_path = os.environ.get("PATH", "")
        if BIN_DIR.exists() and bin_str.lower() not in current_path.lower():
            os.environ["PATH"] = f"{bin_str}{os.pathsep}{current_path}" if current_path else bin_str

    def resolve_piper_model(self, lang: str = "id") -> Optional[Path]:
        """Resolve local offline Piper .onnx voice path for 'id' or 'en'."""
        candidates: list[str] = []
        if lang == "en":
            candidates.extend(
                [
                    self.piper_voice_en_path.strip(),
                    str(PIPER_DIR / "en_US-amy-medium.onnx"),
                    self.nova_piper_model_path.strip(),
                    self.piper_voice_id_path.strip(),
                    str(PIPER_DIR / "id_ID-news_tts-medium.onnx"),
                ]
            )
        else:
            candidates.extend(
                [
                    self.piper_voice_id_path.strip(),
                    self.nova_piper_model_path.strip(),
                    str(PIPER_DIR / "id_ID-news_tts-medium.onnx"),
                    self.piper_voice_en_path.strip(),
                    str(PIPER_DIR / "en_US-amy-medium.onnx"),
                ]
            )
        for cand in candidates:
            if cand and Path(cand).exists():
                return Path(cand)
        return None

    def get_secret(self, name: str) -> str:
        """Return secret from settings/env first, then Windows Credential Manager."""
        attr_val = getattr(self, name.lower(), "") or os.environ.get(name.upper(), "")
        if attr_val:
            return str(attr_val).strip()
        if keyring is not None:
            try:
                stored = keyring.get_password(KEYRING_SERVICE, name.lower())
                if stored:
                    return stored.strip()
            except Exception:
                pass
        return ""

    def set_secret(self, name: str, value: str) -> bool:
        """Persist a secret in Windows Credential Manager (never in Supabase)."""
        clean = value.strip()
        os.environ[name.upper()] = clean
        if hasattr(self, name.lower()):
            setattr(self, name.lower(), clean)
        if keyring is not None:
            try:
                if clean:
                    keyring.set_password(KEYRING_SERVICE, name.lower(), clean)
                else:
                    try:
                        keyring.delete_password(KEYRING_SERVICE, name.lower())
                    except Exception:
                        pass
                return True
            except Exception:
                return False
        return False


def get_fernet(settings: NovaSettings) -> Fernet:
    """Return a Fernet cipher backed by env/keyring key, generating one if absent."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    key = settings.get_secret("nova_token_encryption_key")
    key_file = DATA_DIR / ".fernet.key"
    if not key and key_file.exists():
        key = key_file.read_text(encoding="utf-8").strip()
    if not key:
        key = Fernet.generate_key().decode("ascii")
        if not settings.set_secret("nova_token_encryption_key", key):
            key_file.write_text(key, encoding="utf-8")
    return Fernet(key.encode("ascii"))


@lru_cache(maxsize=1)
def get_settings() -> NovaSettings:
    """Return cached NovaSettings instance."""
    settings = NovaSettings()
    settings.ensure_dirs()
    return settings


def save_env_values(updates: dict[str, str], env_path: Optional[Path] = None) -> Path:
    """Update non-secret or local config keys in desktop/.env safely."""
    target = env_path or (DESKTOP_DIR / ".env")
    existing: dict[str, str] = {}
    order: list[str] = []
    if target.exists():
        for raw_line in target.read_text(encoding="utf-8").splitlines():
            stripped = raw_line.strip()
            if not stripped or stripped.startswith("#") or "=" not in raw_line:
                order.append(raw_line)
                continue
            k, v = raw_line.split("=", 1)
            k = k.strip()
            existing[k] = v
            order.append(k)
    for k, v in updates.items():
        if k not in existing:
            order.append(k)
        existing[k] = v
    lines: list[str] = []
    seen_keys: set[str] = set()
    for item in order:
        if item in existing and item not in seen_keys:
            lines.append(f"{item}={existing[item]}")
            seen_keys.add(item)
        elif item not in existing:
            lines.append(item)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target
