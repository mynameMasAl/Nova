"""Supabase JWT verification and Desktop Google OAuth PKCE authentication."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
import webbrowser
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Optional
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen

import jwt
from fastapi import Depends, HTTPException, Request as FastAPIRequest, WebSocket, status

from .config import DATA_DIR, NovaSettings, get_fernet, get_settings

DESKTOP_AUTH_CALLBACK = "http://127.0.0.1:43127/callback"
SESSION_CACHE_FILE = DATA_DIR / "supabase_session.enc"


@dataclass
class AuthenticatedUser:
    """Verified Supabase user identity extracted from a JWT."""

    user_id: str
    email: str = ""
    full_name: str = "Alvin"
    raw_claims: Optional[dict[str, Any]] = None


class SupabaseJWTVerifier:
    """Verify Supabase Bearer JWT tokens using JWKS or project HS256 secret."""

    def __init__(self, settings: NovaSettings) -> None:
        self.settings = settings
        self._jwks_client: Optional[jwt.PyJWKClient] = None

    def _get_jwks_client(self) -> Optional[jwt.PyJWKClient]:
        url = self.settings.supabase_url.rstrip("/")
        if not url:
            return None
        if self._jwks_client is None:
            jwks_url = f"{url}/auth/v1/.well-known/jwks.json"
            self._jwks_client = jwt.PyJWKClient(jwks_url, cache_keys=True)
        return self._jwks_client

    def verify_token(self, token: str) -> AuthenticatedUser:
        """Validate JWT signature, expiration, and ALLOWED_USER_ID match."""
        if not token or not token.strip():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token otorisasi diperlukan.",
            )

        clean_token = token.strip()
        try:
            header = jwt.get_unverified_header(clean_token)
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Format token tidak valid.",
            ) from exc

        alg = header.get("alg", "HS256")
        claims: Optional[dict[str, Any]] = None
        last_error: Optional[Exception] = None

        # 1. Asymmetric verification via Supabase JWKS (ES256 / RS256)
        if alg != "HS256":
            client = self._get_jwks_client()
            if client is not None:
                try:
                    signing_key = client.get_signing_key_from_jwt(clean_token)
                    claims = jwt.decode(
                        clean_token,
                        signing_key.key,
                        algorithms=[alg],
                        audience="authenticated",
                    )
                except Exception as exc:
                    last_error = exc

        # 2. Symmetric verification via SUPABASE_JWT_SECRET (HS256)
        if claims is None:
            secret = self.settings.get_secret("supabase_jwt_secret")
            if secret:
                try:
                    claims = jwt.decode(
                        clean_token,
                        secret,
                        algorithms=["HS256"],
                        audience="authenticated",
                    )
                except Exception as exc:
                    last_error = exc

        # 3. Fallback online validation via Supabase Auth /user endpoint
        if claims is None:
            claims = self._verify_via_auth_api(clean_token)
            if claims is None:
                detail = "Token tidak valid atau kedaluwarsa."
                if last_error is not None:
                    detail = f"Verifikasi token gagal: {last_error}"
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail=detail,
                )

        user_id = str(claims.get("sub", ""))
        if not user_id:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Klaim pengguna tidak ditemukan.",
            )

        allowed = self.settings.allowed_user_id.strip()
        if allowed and user_id != allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Akun tidak diizinkan mengakses desktop Nova.",
            )

        user_meta = claims.get("user_metadata") or {}
        return AuthenticatedUser(
            user_id=user_id,
            email=str(claims.get("email", "")),
            full_name=str(user_meta.get("full_name") or user_meta.get("name") or "Alvin"),
            raw_claims=claims,
        )

    def _verify_via_auth_api(self, token: str) -> Optional[dict[str, Any]]:
        url = self.settings.supabase_url.rstrip("/")
        key = self.settings.supabase_publishable_key.strip()
        if not url or not key:
            return None
        req = Request(
            f"{url}/auth/v1/user",
            headers={
                "apikey": key,
                "Authorization": f"Bearer {token}",
            },
        )
        try:
            with urlopen(req, timeout=8) as resp:
                data = json.load(resp)
            return {
                "sub": data.get("id", ""),
                "email": data.get("email", ""),
                "user_metadata": data.get("user_metadata", {}),
            }
        except Exception:
            return None


def extract_bearer_token(request: FastAPIRequest) -> str:
    """Extract Bearer token from Authorization header."""
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Header Authorization Bearer diperlukan.",
        )
    return auth_header[7:].strip()


def require_auth(request: FastAPIRequest) -> AuthenticatedUser:
    """FastAPI dependency that enforces Supabase JWT verification."""
    svc = getattr(request.app.state, "services", None)
    settings = svc.settings if svc is not None else get_settings()
    token = extract_bearer_token(request)
    verifier = SupabaseJWTVerifier(settings)
    return verifier.verify_token(token)


async def verify_websocket_auth(
    websocket: WebSocket,
    settings: NovaSettings,
) -> Optional[AuthenticatedUser]:
    """Authenticate WebSocket connection via query/header token; close 4401 on failure."""
    auth_header = websocket.headers.get("authorization", "")
    token = ""
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
    if not token:
        token = websocket.query_params.get("token", "").strip()
    verifier = SupabaseJWTVerifier(settings)
    try:
        return verifier.verify_token(token)
    except HTTPException:
        await websocket.close(code=4401, reason="Token tidak valid")
        return None


class DesktopSessionManager:
    """Manages Google OAuth PKCE sign-in and encrypted local session persistence."""

    def __init__(self, settings: Optional[NovaSettings] = None) -> None:
        self.settings = settings or get_settings()
        self.session: dict[str, Any] = {}
        self.load_cached_session()

    def _post_auth(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        url = self.settings.supabase_url.rstrip("/")
        key = self.settings.supabase_publishable_key.strip()
        req = Request(
            f"{url}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "apikey": key},
        )
        with urlopen(req, timeout=15) as resp:
            return json.load(resp)

    def save_session(self, session: dict[str, Any]) -> None:
        """Encrypt and persist Supabase user session locally."""
        self.session = session
        fernet = get_fernet(self.settings)
        token_bytes = fernet.encrypt(json.dumps(session).encode("utf-8"))
        SESSION_CACHE_FILE.write_bytes(token_bytes)

    def load_cached_session(self) -> Optional[dict[str, Any]]:
        """Decrypt cached Supabase session if present."""
        if not SESSION_CACHE_FILE.exists():
            return None
        try:
            fernet = get_fernet(self.settings)
            raw = fernet.decrypt(SESSION_CACHE_FILE.read_bytes())
            self.session = json.loads(raw.decode("utf-8"))
            return self.session
        except Exception:
            self.session = {}
            return None

    def clear_session(self) -> None:
        """Clear local Supabase session."""
        self.session = {}
        if SESSION_CACHE_FILE.exists():
            SESSION_CACHE_FILE.unlink(missing_ok=True)

    @property
    def is_signed_in(self) -> bool:
        """Whether a non-empty user session is loaded."""
        return bool(self.session.get("access_token") and self.session.get("user"))

    @property
    def user_id(self) -> str:
        """Current signed-in user UUID or local fallback identifier."""
        user = self.session.get("user") or {}
        return str(user.get("id") or self.settings.allowed_user_id or "local-alvin")

    @property
    def display_name(self) -> str:
        """User display name from Supabase profile metadata."""
        user = self.session.get("user") or {}
        meta = user.get("user_metadata") or {}
        return str(meta.get("full_name") or meta.get("name") or "Alvin")

    def refresh_if_needed(self) -> bool:
        """Refresh access token if close to expiration."""
        if not self.session.get("refresh_token"):
            return False
        expires_at = float(self.session.get("expires_at") or 0)
        if expires_at and time.time() < expires_at - 90:
            return True
        try:
            refreshed = self._post_auth(
                "/auth/v1/token?grant_type=refresh_token",
                {"refresh_token": self.session["refresh_token"]},
            )
            if "expires_in" in refreshed:
                refreshed["expires_at"] = time.time() + int(refreshed["expires_in"])
            self.save_session(refreshed)
            return True
        except Exception:
            return False

    def login_with_google_pkce(self, timeout_seconds: int = 180) -> dict[str, Any]:
        """Run interactive Google OAuth PKCE flow against Supabase Auth."""
        url = self.settings.supabase_url.rstrip("/")
        key = self.settings.supabase_publishable_key.strip()
        if urlparse(url).scheme != "https" or not key:
            raise RuntimeError("SUPABASE_URL dan SUPABASE_PUBLISHABLE_KEY belum diatur.")

        verifier = secrets.token_urlsafe(48)
        digest = hashlib.sha256(verifier.encode("ascii")).digest()
        challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
        result: dict[str, str] = {}

        class CallbackHandler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                parts = urlparse(self.path)
                params = parse_qs(parts.query)
                if parts.path != "/callback":
                    self.send_error(404)
                    return
                if params.get("error"):
                    result["error"] = params["error_description"][0] if params.get("error_description") else params["error"][0]
                    self.send_response(400)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.end_headers()
                    self.wfile.write("Login Google gagal. Kembali ke aplikasi Nova.".encode("utf-8"))
                    return
                if not params.get("code"):
                    self.send_error(400, "Kode login Nova belum diterima.")
                    return
                result["code"] = params["code"][0]
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(
                    "<html><body style='background:#05060A;color:#fff;font-family:Inter,sans-serif;display:flex;align-items:center;justify-content:center;height:100vh'>"
                    "<div><h2>Login Nova diterima.</h2><p>Kamu bisa menutup tab ini dan kembali ke desktop Nova.</p></div>"
                    "</body></html>".encode("utf-8")
                )

            def log_message(self, *_args: Any) -> None:
                pass

        with HTTPServer(("127.0.0.1", 43127), CallbackHandler) as server:
            server.timeout = 1
            params = urlencode(
                {
                    "provider": "google",
                    "redirect_to": DESKTOP_AUTH_CALLBACK,
                    "code_challenge": challenge,
                    "code_challenge_method": "s256",
                }
            )
            webbrowser.open(f"{url}/auth/v1/authorize?{params}")
            deadline = time.monotonic() + timeout_seconds
            while not result and time.monotonic() < deadline:
                server.handle_request()

        if not result:
            raise TimeoutError("Waktu tunggu login Google habis.")
        if "error" in result:
            raise RuntimeError(f"OAuth error: {result['error']}")

        try:
            session = self._post_auth(
                "/auth/v1/token?grant_type=pkce",
                {"auth_code": result["code"], "code_verifier": verifier},
            )
        except HTTPError as err:
            body = err.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"Gagal menukar kode login (HTTP {err.code}): {body}") from err

        if "expires_in" in session:
            session["expires_at"] = time.time() + int(session["expires_in"])
        self.save_session(session)
        return session
