"""Convenience launcher script for Nova Desktop."""

import os
import sys
from pathlib import Path

if sys.stdout is None or sys.stderr is None:
    try:
        log_dir = Path(__file__).resolve().parent / ".nova_data" / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        _log = open(log_dir / "nova_desktop.log", "a", encoding="utf-8", buffering=1)
    except OSError:
        _log = open(os.devnull, "w", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = _log
    if sys.stderr is None:
        sys.stderr = _log

from nova_desktop.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main(headless="--headless" in sys.argv))
