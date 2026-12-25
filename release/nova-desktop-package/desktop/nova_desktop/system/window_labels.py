"""Visible accessibility labels for a single foreground Windows window.

Uses in-process ``uiautomation`` (COM) first (~30 ms warm) and falls back to
PowerShell UIAutomationClient (~650 ms) only if the Python COM path fails.
Password, offscreen, and editable text controls are strictly excluded.
"""

from __future__ import annotations

import ctypes
import json
import subprocess
import sys

_SCRIPT = r"""
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName UIAutomationClient
$root=[Windows.Automation.AutomationElement]::FromHandle([IntPtr]::new(HANDLE))
$walker=[Windows.Automation.TreeWalker]::ControlViewWalker
$queue=[Collections.Queue]::new()
$queue.Enqueue($root)
$labels=[Collections.Generic.List[string]]::new()
$count=0
while ($queue.Count -and $count -lt 90 -and $labels.Count -lt 16) {
  $node=$queue.Dequeue()
  $count++
  $props=$node.Current
  if ($props.IsPassword -or $props.IsOffscreen) {continue}
  if ($props.ControlType.ProgrammaticName -ne 'ControlType.Edit' -and $props.Name -and !$labels.Contains($props.Name)) {
    $labels.Add($props.Name.Substring(0,[Math]::Min($props.Name.Length,70)))
  }
  $child=$walker.GetFirstChild($node)
  while ($null -ne $child -and $queue.Count -lt 90) {
    $queue.Enqueue($child)
    $child=$walker.GetNextSibling($child)
  }
}
ConvertTo-Json -Compress -InputObject $labels.ToArray()
"""


def _collect_uia_labels(hwnd: int, max_nodes: int = 90, max_labels: int = 16) -> list[str]:
    """Read visible non-sensitive UIA labels in-process via ``uiautomation``."""
    import comtypes
    import uiautomation as auto

    comtypes.CoInitialize()
    try:
        root = auto.ControlFromHandle(hwnd)
        if not root:
            return []
        labels: list[str] = []
        seen: set[str] = set()
        queue = [root]
        count = 0
        while queue and count < max_nodes and len(labels) < max_labels:
            node = queue.pop(0)
            count += 1
            try:
                if node.IsOffscreen:
                    continue
                is_pwd = False
                try:
                    is_pwd = bool(node.GetPropertyValue(auto.PropertyId.IsPasswordProperty))
                except Exception:
                    is_pwd = bool(getattr(node, "IsPassword", False))
                if is_pwd:
                    continue
                ctype = node.ControlTypeName
                name = (node.Name or "").strip()
                if ctype != "EditControl" and name and name not in seen:
                    seen.add(name)
                    labels.append(name[:70])
                child = node.GetFirstChildControl()
                while child is not None and len(queue) < max_nodes:
                    queue.append(child)
                    child = child.GetNextSiblingControl()
            except Exception:
                continue
        return labels
    finally:
        comtypes.CoUninitialize()


def _powershell_labels(hwnd: int) -> list[str]:
    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _SCRIPT.replace("HANDLE", str(hwnd))],
            timeout=2,
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        raw = proc.stdout.decode("utf-8-sig").strip()
        if not raw:
            return []
        labels = json.loads(raw)
        if isinstance(labels, str):
            return [labels]
        if isinstance(labels, list):
            return [s for s in labels if isinstance(s, str)]
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return []


def window_labels() -> list[str]:
    if sys.platform != "win32":
        return []
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    handle = user32.GetForegroundWindow()
    if not handle:
        return []
    labels: list[str]
    try:
        labels = _collect_uia_labels(int(handle))
    except Exception:
        labels = _powershell_labels(int(handle))
    if user32.GetForegroundWindow() != handle:
        return []
    return labels
