"""Desktop file search (Everything es.exe + Python fallback), read, open, and gated move/delete."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Optional

from ..agent.approval import ToolRisk
from ..config import NovaSettings, get_settings
from .base import NovaTool


def _safe_search_roots() -> list[Path]:
    home = Path.home()
    candidates = [home / "Desktop", home / "Documents", home / "Downloads", Path.cwd()]
    return [p for p in candidates if p.exists()]


_SENSITIVE_DIR_NAMES = frozenset({".nova_data", ".ssh", ".gnupg", ".aws", ".kube", ".docker"})
_SENSITIVE_FILENAMES = frozenset({".env", ".fernet.key", "key.properties", "id_rsa", "id_ed25519", "id_ecdsa", "credentials"})
_SENSITIVE_EXTS = (".key", ".pem", ".p12", ".pfx", ".jks", ".keystore", ".enc")
_SYSTEM_ROOT_NAMES = frozenset({"windows", "program files", "program files (x86)", "programdata", "system volume information"})


def is_sensitive_path(path: Path, *, write: bool = False) -> bool:
    """Block reading/modifying secrets, keystores, Nova data dirs, or OS system dirs."""
    resolved = path.expanduser().resolve()
    name_low = resolved.name.lower()
    if name_low in _SENSITIVE_FILENAMES:
        return True
    if name_low.startswith(".env.") and name_low != ".env.example":
        return True
    if name_low.endswith(_SENSITIVE_EXTS):
        return True
    parts_low = {part.lower() for part in resolved.parts}
    if parts_low & _SENSITIVE_DIR_NAMES:
        return True
    if write and len(resolved.parts) >= 2 and resolved.parts[1].lower() in _SYSTEM_ROOT_NAMES:
        return True
    return False


class FilesSearchTool(NovaTool):
    name = "files_search"
    description = "Mencari file/folder di desktop menggunakan Everything (es.exe) atau pemindaian Python."
    risk = ToolRisk.READ
    parameters = {
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "limit": {"type": "integer", "default": 15},
        },
        "required": ["query"],
    }

    def __init__(self, settings: Optional[NovaSettings] = None) -> None:
        self.settings = settings or get_settings()

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        query = str(arguments["query"]).strip()
        limit = max(1, min(50, int(arguments.get("limit", 15))))
        if not query:
            return {"ok": False, "results": [], "source": "none"}

        es_path = shutil.which(self.settings.nova_everything_cli)
        if es_path:
            try:
                proc = subprocess.run(
                    [es_path, "-n", str(limit), query],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
                if proc.returncode == 0:
                    lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
                    return {"ok": True, "source": "everything", "results": lines[:limit]}
            except Exception:
                pass

        # Fallback: bounded os.walk across safe user folders
        matches: list[str] = []
        q_lower = query.lower()
        skip_dirs = {".git", ".venv", "venv", "node_modules", "__pycache__", ".dart_tool", "build"}
        for root in _safe_search_roots():
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames if d not in skip_dirs]
                for fname in filenames:
                    if q_lower in fname.lower():
                        matches.append(str(Path(dirpath) / fname))
                        if len(matches) >= limit:
                            return {"ok": True, "source": "python_walk", "results": matches}
        return {"ok": True, "source": "python_walk", "results": matches}


class FilesReadTool(NovaTool):
    name = "files_read"
    description = "Membaca ringkasan teks dari sebuah berkas lokal (maksimal 8 KB)."
    risk = ToolRisk.READ
    parameters = {
        "type": "object",
        "properties": {"path": {"type": "string"}},
        "required": ["path"],
    }

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        target = Path(str(arguments["path"])).expanduser().resolve()
        if is_sensitive_path(target, write=False):
            return {"ok": False, "blocked": True, "message": "Akses ditolak: berkas sensitif atau rahasia dilindungi."}
        if not target.exists() or not target.is_file():
            return {"ok": False, "message": "Berkas tidak ditemukan."}
        try:
            text = target.read_text(encoding="utf-8", errors="replace")[:8192]
            return {"ok": True, "path": str(target), "preview": text}
        except OSError as exc:
            return {"ok": False, "message": str(exc)}


_FOLDER_ALIAS_DIRS: dict[str, str] = {
    "downloads": "Downloads",
    "download": "Downloads",
    "unduhan": "Downloads",
    "documents": "Documents",
    "document": "Documents",
    "dokumen": "Documents",
    "desktop": "Desktop",
    "destop": "Desktop",
    "pictures": "Pictures",
    "gambar": "Pictures",
    "photos": "Pictures",
    "foto": "Pictures",
    "music": "Music",
    "musik": "Music",
    "videos": "Videos",
    "video": "Videos",
}

_EXPLORER_HOME_ALIASES = {
    "",
    "file explorer",
    "explorer",
    "windows explorer",
    "explorer.exe",
    "file manager",
    "filemanager",
    "berkas penjelajah",
    "penjelajah berkas",
    "folder explorer",
    "file eksplorer",
    "eksplorer",
    "windows eksplorer",
    "home",
    "rumah",
    "beranda",
    "profil",
    "user",
    "my computer",
    "this pc",
}


def resolve_explorer_target(raw: str) -> Optional[Path]:
    """Resolve a File Explorer target from empty text, folder alias, or path.

    Returns a resolved Path (folder or file) or None when an explicit path/name
    cannot be found under the user profile or common folders.
    """
    text = str(raw or "").strip().strip('"\'')
    key = " ".join(text.lower().split())
    home = Path.home()
    if key in _EXPLORER_HOME_ALIASES:
        return home.resolve()
    if key in _FOLDER_ALIAS_DIRS:
        folder = _FOLDER_ALIAS_DIRS[key]
        for candidate in (home / folder, home / "OneDrive" / folder):
            if candidate.exists():
                return candidate.resolve()
        return home.resolve()
    if text:
        expanded = Path(os.path.expandvars(os.path.expanduser(text)))
        try:
            if expanded.exists():
                return expanded.resolve()
        except OSError:
            pass
    bases = [home, home / "Desktop", home / "Documents", home / "Downloads", home / "OneDrive"]
    for base in bases:
        try:
            candidate = base / text
            if text and candidate.exists():
                return candidate.resolve()
        except OSError:
            continue
    if key and key not in _EXPLORER_HOME_ALIASES:
        for base in bases:
            try:
                if not base.exists():
                    continue
                for child in base.iterdir():
                    if child.name.lower() == key:
                        return child.resolve()
            except OSError:
                continue
    return None


class FilesOpenExplorerTool(NovaTool):
    name = "files_open_explorer"
    description = (
        "Membuka File Explorer Windows di folder pengguna (default) atau folder/berkas tertentu, "
        "mendukung alias seperti 'Downloads', 'Dokumen', 'Desktop', 'Gambar', 'Musik', 'Video'."
    )
    risk = ToolRisk.LIGHT_WRITE
    parameters = {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "default": "",
                "description": "Folder/berkas atau alias; kosongkan untuk membuka folder pengguna di File Explorer.",
            }
        },
    }

    def describe_action(self, arguments: dict[str, Any]) -> str:
        raw = str(arguments.get("path") or "").strip()
        return f"Buka File Explorer di {raw or 'folder pengguna'}?"

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        raw = str(arguments.get("path") or "").strip()
        target = resolve_explorer_target(raw)
        if target is None:
            return {"ok": False, "message": f"Folder atau berkas '{raw}' tidak ditemukan."}
        if sys.platform == "win32":
            if target.is_file():
                subprocess.Popen(["explorer", "/select,", str(target)])
            else:
                subprocess.Popen(["explorer", str(target)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(target)])
        else:
            subprocess.Popen(["xdg-open", str(target if target.is_dir() else target.parent)])
        return {"ok": True, "opened": str(target), "kind": "file" if target.is_file() else "folder"}


class FilesMoveTool(NovaTool):
    name = "files_move"
    description = "Memindahkan daftar berkas ke folder tujuan. WAJIB melewati persetujuan Alvin."
    risk = ToolRisk.DESTRUCTIVE
    parameters = {
        "type": "object",
        "properties": {
            "sources": {"type": "array", "items": {"type": "string"}},
            "destination": {"type": "string"},
        },
        "required": ["sources", "destination"],
    }

    def describe_action(self, arguments: dict[str, Any]) -> str:
        sources = arguments.get("sources") or []
        dest = arguments.get("destination", "")
        return f"Pindahkan {len(sources)} berkas ke folder {dest}?"

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        dest = Path(str(arguments["destination"])).expanduser().resolve()
        if is_sensitive_path(dest, write=True):
            return {"ok": False, "blocked": True, "message": "Tujuan ditolak: folder sensitif atau sistem dilindungi."}
        dest.mkdir(parents=True, exist_ok=True)
        moved: list[str] = []
        blocked: list[str] = []
        for raw_src in arguments.get("sources") or []:
            src = Path(str(raw_src)).expanduser().resolve()
            if is_sensitive_path(src, write=True):
                blocked.append(str(src))
                continue
            if src.exists():
                target = dest / src.name
                shutil.move(str(src), str(target))
                moved.append(str(target))
        if blocked and not moved:
            return {"ok": False, "blocked": True, "message": "Akses ditolak: berkas sensitif atau sistem dilindungi."}
        return {"ok": True, "moved_count": len(moved), "moved": moved, "blocked": blocked}


class FilesDeleteTool(NovaTool):
    name = "files_delete"
    description = "Menghapus berkas secara permanen. WAJIB melewati persetujuan Alvin."
    risk = ToolRisk.DESTRUCTIVE
    parameters = {
        "type": "object",
        "properties": {"paths": {"type": "array", "items": {"type": "string"}}},
        "required": ["paths"],
    }

    def describe_action(self, arguments: dict[str, Any]) -> str:
        paths = arguments.get("paths") or []
        return f"Hapus permanen {len(paths)} berkas?"

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        deleted: list[str] = []
        blocked: list[str] = []
        for raw_path in arguments.get("paths") or []:
            target = Path(str(raw_path)).expanduser().resolve()
            if is_sensitive_path(target, write=True):
                blocked.append(str(target))
                continue
            if target.exists() and target.is_file():
                target.unlink()
                deleted.append(str(target))
        if blocked and not deleted:
            return {"ok": False, "blocked": True, "message": "Akses ditolak: berkas sensitif atau sistem dilindungi."}
        return {"ok": True, "deleted_count": len(deleted), "deleted": deleted, "blocked": blocked}
