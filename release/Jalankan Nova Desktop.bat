@echo off
title Nova Desktop
cd /d "%~dp0..\desktop"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" run_nova.py
) else (
    ".venv\Scripts\python.exe" run_nova.py
)
