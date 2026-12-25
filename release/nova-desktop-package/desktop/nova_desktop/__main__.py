"""Main entrypoint launching FastAPI background server + PySide6 Nova Desktop & Nova Pill."""

from __future__ import annotations

import logging
import os
import sys
import threading
from pathlib import Path
from typing import Optional

import uvicorn
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from .api.app import NovaBackendServices, create_app
from .ui.main_window import NovaMainWindow


def _ensure_stdio() -> None:
    """Redirect None stdout/stderr (when launched via pythonw.exe) to a local log file."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        log_dir = Path(__file__).resolve().parent.parent / ".nova_data" / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        stream = open(log_dir / "nova_desktop.log", "a", encoding="utf-8", buffering=1)
    except OSError:
        stream = open(os.devnull, "w", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


def main(headless: bool = False) -> int:
    """Start FastAPI server and (unless headless=True) the PySide6 desktop UI + Nova Pill."""
    _ensure_stdio()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    services = NovaBackendServices()
    app = create_app(services)

    if headless:
        uvicorn.run(
            app,
            host=services.settings.nova_server_host,
            port=services.settings.nova_server_port,
            log_level="info",
            log_config=None,
        )
        return 0

    server_cfg = uvicorn.Config(
        app,
        host=services.settings.nova_server_host,
        port=services.settings.nova_server_port,
        log_level="warning",
        log_config=None,
        use_colors=False,
    )
    server = uvicorn.Server(server_cfg)
    srv_thread = threading.Thread(target=server.run, name="nova-fastapi", daemon=True)
    srv_thread.start()

    qt_app = QApplication(sys.argv)
    qt_app.setQuitOnLastWindowClosed(False)
    icon_path = Path(__file__).resolve().parent / "assets" / "nova_icon.ico"
    if icon_path.exists():
        qt_app.setWindowIcon(QIcon(str(icon_path)))

    def _stop_server() -> None:
        server.should_exit = True

    win = NovaMainWindow(services, on_quit_callback=_stop_server)
    win.show()
    code = qt_app.exec()
    server.should_exit = True
    return int(code)


if __name__ == "__main__":
    headless_flag = "--headless" in sys.argv
    raise SystemExit(main(headless=headless_flag))
