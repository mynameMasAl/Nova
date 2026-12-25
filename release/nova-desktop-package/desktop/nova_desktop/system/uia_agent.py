"""Skydive-inspired Windows UI Automation dual-mode perception & background action engine.

Provides:
- Fast in-process UI tree observation (`observe_ui_tree`) returning visible,
  non-password interactive controls with normalized (0..1000) bounding boxes.
- Background action mode (`ax_click`, `ax_set_value`, `ax_focus`) via UIA
  Invoke/Selection/Toggle/Value patterns — operates without moving the user's
  physical cursor or stealing focus whenever supported by the target app.
- Set-of-Marks rendering (`render_set_of_marks_png`) overlaying numbered badges
  onto in-memory screenshots so Vision LLMs pick element IDs instead of pixels.
- Physical input tick reader (`get_last_input_tick`) so closed-loop tasks can
  yield immediately when the user touches the mouse or keyboard.
"""

from __future__ import annotations

import ctypes
import io
import re
import sys
from dataclasses import dataclass
from typing import Any, Optional

from PIL import Image, ImageDraw

INTERACTIVE_ROLES = {
    "ButtonControl": "button",
    "HyperlinkControl": "link",
    "MenuItemControl": "menu",
    "TabItemControl": "tab",
    "ListItemControl": "item",
    "TreeItemControl": "item",
    "CheckBoxControl": "checkbox",
    "RadioButtonControl": "radio",
    "ComboBoxControl": "dropdown",
    "EditControl": "input",
    "SplitButtonControl": "button",
    "SliderControl": "slider",
}


@dataclass
class UIElementInfo:
    """Compact metadata for one visible non-sensitive UI control."""

    element_id: int
    name: str
    role: str
    control_type: str
    rect: tuple[int, int, int, int]  # left, top, right, bottom (px)
    center_norm: tuple[int, int]     # x, y in [0..1000]
    supports_invoke: bool = False
    supports_value: bool = False
    supports_select: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.element_id,
            "name": self.name,
            "role": self.role,
            "rect": list(self.rect),
            "center_norm": list(self.center_norm),
            "supports_invoke": self.supports_invoke,
            "supports_value": self.supports_value,
            "supports_select": self.supports_select,
        }


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


def get_last_input_tick() -> int:
    """Return Windows ``GetLastInputInfo().dwTime`` (0 on non-Windows)."""
    if sys.platform != "win32":
        return 0
    try:
        info = _LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(_LASTINPUTINFO)
        if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return int(info.dwTime)
    except Exception:
        pass
    return 0


def _screen_dimensions() -> tuple[int, int]:
    if sys.platform != "win32":
        return 1920, 1080
    try:
        user32 = ctypes.windll.user32
        w = max(1, int(user32.GetSystemMetrics(0)))
        h = max(1, int(user32.GetSystemMetrics(1)))
        return w, h
    except Exception:
        return 1920, 1080


def _foreground_hwnd() -> int:
    if sys.platform != "win32":
        return 0
    try:
        user32 = ctypes.windll.user32
        user32.GetForegroundWindow.restype = ctypes.c_void_p
        return int(user32.GetForegroundWindow() or 0)
    except Exception:
        return 0


def _is_password_node(node: Any, auto_mod: Any) -> bool:
    try:
        prop_id = getattr(getattr(auto_mod, "PropertyId", None), "IsPasswordProperty", None)
        if prop_id is not None:
            return bool(node.GetPropertyValue(prop_id))
    except Exception:
        pass
    try:
        return bool(getattr(node, "IsPassword", False))
    except Exception:
        return False


def _iter_ui_nodes(hwnd: int, max_nodes: int = 160):
    """Yield `(node, ctype, name, rect, is_pwd)` tuples in BFS order with COM lifecycle."""
    if sys.platform != "win32" or not hwnd:
        return
    import comtypes
    import uiautomation as auto

    comtypes.CoInitialize()
    try:
        root = auto.ControlFromHandle(hwnd)
        if not root:
            return
        queue = [root]
        visited = 0
        while queue and visited < max_nodes:
            node = queue.pop(0)
            visited += 1
            try:
                if getattr(node, "IsOffscreen", False):
                    continue
                is_pwd = _is_password_node(node, auto)
                ctype = str(getattr(node, "ControlTypeName", "") or "")
                raw_name = "" if is_pwd else str(getattr(node, "Name", "") or "").strip()
                br = getattr(node, "BoundingRectangle", None)
                if br is not None:
                    rect = (int(br.left), int(br.top), int(br.right), int(br.bottom))
                else:
                    rect = (0, 0, 0, 0)
                yield node, ctype, raw_name, rect, is_pwd
                child = node.GetFirstChildControl()
                while child is not None and len(queue) < max_nodes:
                    queue.append(child)
                    child = child.GetNextSiblingControl()
            except Exception:
                continue
    finally:
        comtypes.CoUninitialize()


def _supports_pattern(node: Any, method_name: str) -> bool:
    try:
        fn = getattr(node, method_name, None)
        return fn is not None and fn() is not None
    except Exception:
        return False


def observe_ui_tree(
    hwnd: Optional[int] = None,
    *,
    max_nodes: int = 160,
    max_elements: int = 32,
) -> list[UIElementInfo]:
    """Return compact interactive UI elements for the target (or foreground) window."""
    if sys.platform != "win32":
        return []
    target_hwnd = int(hwnd or _foreground_hwnd())
    if not target_hwnd:
        return []
    sw, sh = _screen_dimensions()
    elements: list[UIElementInfo] = []
    seen_keys: set[tuple[str, int, int]] = set()
    for node, ctype, name, rect, is_pwd in _iter_ui_nodes(target_hwnd, max_nodes=max_nodes):
        if is_pwd or ctype not in INTERACTIVE_ROLES:
            continue
        left, top, right, bottom = rect
        if right <= left or bottom <= top:
            continue
        if ctype == "EditControl":
            # Never expose typed text values inside input boxes; only expose role/label if short.
            clean_name = name[:40] if name else "input"
        else:
            if not name:
                continue
            clean_name = name[:70]
        cx = max(0, min(1000, int(round(((left + right) / 2.0) * 1000.0 / sw))))
        cy = max(0, min(1000, int(round(((top + bottom) / 2.0) * 1000.0 / sh))))
        dedupe = (clean_name.lower(), cx // 10, cy // 10)
        if dedupe in seen_keys:
            continue
        seen_keys.add(dedupe)
        elements.append(
            UIElementInfo(
                element_id=len(elements) + 1,
                name=clean_name,
                role=INTERACTIVE_ROLES[ctype],
                control_type=ctype,
                rect=rect,
                center_norm=(cx, cy),
                supports_invoke=_supports_pattern(node, "GetInvokePattern"),
                supports_value=_supports_pattern(node, "GetValuePattern"),
                supports_select=_supports_pattern(node, "GetSelectionItemPattern"),
            )
        )
        if len(elements) >= max_elements:
            break
    return elements


def _match_score(query: str, name: str) -> int:
    q = " ".join(query.lower().split())
    n = " ".join(name.lower().split())
    if not q or not n:
        return 0
    if q == n:
        return 100
    if n.startswith(q):
        return 80
    if re.search(rf"\b{re.escape(q)}\b", n):
        return 70
    if q in n:
        return 50
    return 0


def _locate_live_node(target: str | int, hwnd: int, max_nodes: int = 180):
    """Find a live UIA node matching either integer element_id (from observe_ui_tree) or label."""
    if sys.platform != "win32" or not hwnd:
        return None, None
    import comtypes
    import uiautomation as auto

    comtypes.CoInitialize()
    try:
        root = auto.ControlFromHandle(hwnd)
        if not root:
            return None, None
        sw, sh = _screen_dimensions()
        is_id = isinstance(target, int) or (isinstance(target, str) and target.strip().isdigit())
        want_id = int(target) if is_id else 0
        query = str(target or "").strip()

        queue = [root]
        visited = 0
        seen_keys: set[tuple[str, int, int]] = set()
        elem_idx = 0
        best_score = 0
        best_tuple = (None, None)

        while queue and visited < max_nodes:
            node = queue.pop(0)
            visited += 1
            try:
                if getattr(node, "IsOffscreen", False):
                    continue
                is_pwd = _is_password_node(node, auto)
                if is_pwd:
                    continue
                ctype = str(getattr(node, "ControlTypeName", "") or "")
                raw_name = str(getattr(node, "Name", "") or "").strip()
                br = getattr(node, "BoundingRectangle", None)
                rect = (int(br.left), int(br.top), int(br.right), int(br.bottom)) if br else (0, 0, 0, 0)
                left, top, right, bottom = rect
                if ctype in INTERACTIVE_ROLES and right > left and bottom > top:
                    clean_name = (raw_name[:40] if raw_name else "input") if ctype == "EditControl" else raw_name[:70]
                    if clean_name:
                        cx = max(0, min(1000, int(round(((left + right) / 2.0) * 1000.0 / sw))))
                        cy = max(0, min(1000, int(round(((top + bottom) / 2.0) * 1000.0 / sh))))
                        dedupe = (clean_name.lower(), cx // 10, cy // 10)
                        if dedupe not in seen_keys:
                            seen_keys.add(dedupe)
                            elem_idx += 1
                            meta = UIElementInfo(
                                element_id=elem_idx,
                                name=clean_name,
                                role=INTERACTIVE_ROLES[ctype],
                                control_type=ctype,
                                rect=rect,
                                center_norm=(cx, cy),
                            )
                            if is_id and elem_idx == want_id:
                                return node, meta
                            if not is_id:
                                score = _match_score(query, clean_name)
                                if score > best_score:
                                    best_score = score
                                    best_tuple = (node, meta)
                                    if score == 100:
                                        return node, meta
                child = node.GetFirstChildControl()
                while child is not None and len(queue) < max_nodes:
                    queue.append(child)
                    child = child.GetNextSiblingControl()
            except Exception:
                continue
        return best_tuple
    except Exception:
        return None, None
    finally:
        comtypes.CoUninitialize()


def _run_background_invoke(node: Any, meta: UIElementInfo) -> dict[str, Any]:
    """Attempt Invoke/Select/Toggle without moving the physical mouse cursor."""
    if sys.platform != "win32":
        return {"ok": False, "message": "UIA background hanya tersedia di Windows."}
    import comtypes

    comtypes.CoInitialize()
    try:
        try:
            inv = node.GetInvokePattern()
            if inv is not None:
                inv.Invoke()
                return {
                    "ok": True,
                    "mode": "background",
                    "action": "invoke",
                    "name": meta.name,
                    "role": meta.role,
                    "center_norm": list(meta.center_norm),
                }
        except Exception:
            pass
        try:
            sel = node.GetSelectionItemPattern()
            if sel is not None:
                sel.Select()
                return {
                    "ok": True,
                    "mode": "background",
                    "action": "select",
                    "name": meta.name,
                    "role": meta.role,
                    "center_norm": list(meta.center_norm),
                }
        except Exception:
            pass
        try:
            tog = node.GetTogglePattern()
            if tog is not None:
                tog.Toggle()
                return {
                    "ok": True,
                    "mode": "background",
                    "action": "toggle",
                    "name": meta.name,
                    "role": meta.role,
                    "center_norm": list(meta.center_norm),
                }
        except Exception:
            pass
        return {
            "ok": False,
            "name": meta.name,
            "role": meta.role,
            "fallback_center_norm": list(meta.center_norm),
            "message": f"Elemen '{meta.name}' tidak mendukung klik latar belakang; gunakan koordinat {meta.center_norm}.",
        }
    finally:
        comtypes.CoUninitialize()


def ax_click(target: str | int, hwnd: Optional[int] = None) -> dict[str, Any]:
    """Locate a UI element by ID or label and invoke it in background mode."""
    if sys.platform != "win32":
        return {"ok": False, "message": "UIA hanya tersedia di Windows."}
    target_hwnd = int(hwnd or _foreground_hwnd())
    if not target_hwnd:
        return {"ok": False, "message": "Tidak ada jendela aktif."}
    node, meta = _locate_live_node(target, target_hwnd)
    if node is None or meta is None:
        return {"ok": False, "message": f"Elemen '{target}' tidak ditemukan di pohon UIA jendela aktif."}
    return _run_background_invoke(node, meta)


def ax_set_value(target: str | int, text: str, hwnd: Optional[int] = None) -> dict[str, Any]:
    """Set text on a named non-password UIA input control without moving the cursor."""
    if sys.platform != "win32":
        return {"ok": False, "message": "UIA hanya tersedia di Windows."}
    target_hwnd = int(hwnd or _foreground_hwnd())
    if not target_hwnd:
        return {"ok": False, "message": "Tidak ada jendela aktif."}
    node, meta = _locate_live_node(target, target_hwnd)
    if node is None or meta is None:
        return {"ok": False, "message": f"Kolom '{target}' tidak ditemukan di pohon UIA."}
    import comtypes

    comtypes.CoInitialize()
    try:
        val_pat = node.GetValuePattern()
        if val_pat is not None:
            val_pat.SetValue(str(text))
            return {
                "ok": True,
                "mode": "background",
                "action": "set_value",
                "name": meta.name,
                "typed_chars": len(str(text)),
                "center_norm": list(meta.center_norm),
            }
        return {
            "ok": False,
            "name": meta.name,
            "fallback_center_norm": list(meta.center_norm),
            "message": f"Kolom '{meta.name}' tidak mendukung ValuePattern.",
        }
    except Exception as exc:
        return {
            "ok": False,
            "name": meta.name,
            "fallback_center_norm": list(meta.center_norm),
            "message": str(exc),
        }
    finally:
        comtypes.CoUninitialize()


def format_elements_for_prompt(elements: list[UIElementInfo], limit: int = 24) -> str:
    """Format UIA elements as a concise Set-of-Marks index for LLM prompts."""
    if not elements:
        return "(tidak ada kontrol UIA interaktif terdeteksi)"
    lines: list[str] = []
    for el in elements[:limit]:
        cx, cy = el.center_norm
        cap = ""
        if el.supports_invoke or el.supports_select:
            cap = " [ax_click]"
        elif el.supports_value:
            cap = " [ax_set_value]"
        lines.append(f"[{el.element_id}] {el.role} \"{el.name}\" ({cx},{cy}){cap}")
    return "\n".join(lines)


def render_set_of_marks_png(png_bytes: bytes, elements: list[UIElementInfo], limit: int = 24) -> bytes:
    """Overlay crisp numbered Set-of-Marks tags onto an in-memory PNG screenshot."""
    if not png_bytes or not elements:
        return png_bytes
    try:
        img = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        w, h = img.size
        for el in elements[:limit]:
            cx = int(round(el.center_norm[0] * w / 1000.0))
            cy = int(round(el.center_norm[1] * h / 1000.0))
            bx = max(2, min(w - 24, cx - 10))
            by = max(2, min(h - 16, cy - 8))
            tag = str(el.element_id)
            tag_w = max(16, 7 * len(tag) + 6)
            draw.rounded_rectangle([bx, by, bx + tag_w, by + 15], radius=4, fill=(58, 70, 230, 220), outline=(255, 255, 255, 210), width=1)
            draw.text((bx + 4, by + 2), tag, fill=(255, 255, 255, 255))
        merged = Image.alpha_composite(img, overlay).convert("RGB")
        buf = io.BytesIO()
        merged.save(buf, format="PNG", optimize=False)
        return buf.getvalue()
    except Exception:
        return png_bytes
