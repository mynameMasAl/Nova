"""Allowlisted desktop script runner (strict directory confinement + approval gate)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

from ..agent.approval import ToolRisk
from ..config import ALLOWED_SCRIPTS_DIR
from .base import NovaTool


class ScriptsRunTool(NovaTool):
    name = "scripts_run"
    description = (
        "Menjalankan skrip dari folder whitelist desktop/scripts/. "
        "WAJIB melewati persetujuan Alvin dan dibatasi timeout."
    )
    risk = ToolRisk.DESTRUCTIVE
    parameters = {
        "type": "object",
        "properties": {
            "script_name": {"type": "string", "description": "Nama berkas skrip di folder scripts/"},
            "args": {"type": "array", "items": {"type": "string"}, "default": []},
        },
        "required": ["script_name"],
    }

    def describe_action(self, arguments: dict[str, Any]) -> str:
        name = arguments.get("script_name", "")
        return f"Jalankan skrip {name} di desktop?"

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        ALLOWED_SCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
        root = ALLOWED_SCRIPTS_DIR.resolve()
        candidate = (root / str(arguments["script_name"])).resolve()
        if not candidate.is_relative_to(root):
            return {"ok": False, "message": "Akses ditolak: skrip harus berada di dalam folder scripts/."}
        if not candidate.exists() or not candidate.is_file():
            return {"ok": False, "message": f"Skrip '{arguments['script_name']}' tidak ditemukan."}

        extra_args = [str(a) for a in (arguments.get("args") or [])]
        if candidate.suffix.lower() == ".py":
            cmd = [sys.executable, str(candidate), *extra_args]
        elif candidate.suffix.lower() in (".bat", ".cmd"):
            cmd = ["cmd", "/c", str(candidate), *extra_args]
        elif candidate.suffix.lower() == ".ps1":
            cmd = ["powershell", "-ExecutionPolicy", "Bypass", "-File", str(candidate), *extra_args]
        else:
            return {"ok": False, "message": "Ekstensi skrip tidak diizinkan."}

        proc = subprocess.run(cmd, cwd=str(root), capture_output=True, text=True, timeout=30, check=False)
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": proc.stdout[:3000],
            "stderr": proc.stderr[:1500],
        }
