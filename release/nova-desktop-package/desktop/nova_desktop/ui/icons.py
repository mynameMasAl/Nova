"""Local Figma SVG icon loader preserving intrinsic dimensions and light/dark stroke tinting."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from ..config import ICONS_DIR

ICON_FILES: dict[str, str] = {
    "home": "1f0afbf2dfb51f08.svg",
    "home_dim": "2fe2953ed208843a.svg",
    "tasks": "a1e15eb6a081d516.svg",
    "tasks_dim": "ae1fe90389046c08.svg",
    "mic": "1dfb415d4ac94561.svg",
    "mic_btn": "e52a1a372c6f364b.svg",
    "mic_orb": "7a2ab336f43072c2.svg",
    "mic_pill": "fa0502868a38fe75.svg",
    "modes": "4870f7eddae609ed.svg",
    "modes_dim": "34e7aa4c4eb687c9.svg",
    "settings": "bcea6357a77e53b3.svg",
    "settings_dim": "d740ca5620f36ecb.svg",
    "calendar": "9515040a9d5bcf16.svg",
    "calendar_lg": "2c08edd617c068b9.svg",
    "calendar_card": "c5c2e6d6a7866e04.svg",
    "mail": "5560b89f5507e78d.svg",
    "mail_lg": "bbc08cb0038137b1.svg",
    "mail_card": "a9e21d4b45f8c7b4.svg",
    "research": "cc5ac8c6b445af05.svg",
    "research_card": "e9a0f205d119d1fb.svg",
    "folder": "1b4c469856517be6.svg",
    "folder_card": "01fd4645abdc352d.svg",
    "chat": "62df29a24b8b65fb.svg",
    "chat_lg": "f2f107ba71d21fa9.svg",
    "monitor": "1cbe2ad91c8c7f59.svg",
    "monitor_card": "70228f54d6c9f942.svg",
    "monitor_mode": "75939c70ab8efdd4.svg",
    "shield": "c3feea3dcb8bcf21.svg",
    "shield_lg": "2f54271459a7bcbd.svg",
    "google": "b3affbf30f4830de.svg",
    "keyboard": "600cb23f945a99d1.svg",
    "chev": "7a92c3de682d2bb7.svg",
    "globe": "d361be000154e177.svg",
    "plus": "ea257110950135c5.svg",
    "check": "1d313db4fe79b379.svg",
    "check_sm": "2e31903b6136c017.svg",
    "moon": "25323a0156ca1d82.svg",
    "moon_mode": "2db9581847d5a77c.svg",
    "moon_sm": "30230a44d5f8148b.svg",
    "sun": "0eee46b3525fca2f.svg",
    "clock": "9ff06b98052f8150.svg",
    "clock_sm": "fd0f73b200553682.svg",
    "bell": "e6591bb76c2fb4cc.svg",
    "bell_sm": "2b431976b81fc918.svg",
    "music": "b666bf3fb3ac8df7.svg",
    "music_sm": "de138942117c76c9.svg",
    "stop": "25e3cdd3285ed408.svg",
    "eye": "808c13c284148985.svg",
    "move": "940a034eec5510f0.svg",
    "layers": "d0a7c8be15318565.svg",
    "power": "8437f6b36fb78239.svg",
    "close": "4b3a76991f2fe344.svg",
}


def icon_path(name: str) -> Path:
    """Resolve local SVG file path by semantic icon key."""
    filename = ICON_FILES.get(name, ICON_FILES["monitor"])
    return ICONS_DIR / filename


@lru_cache(maxsize=256)
def load_svg_pixmap(name: str, size: int = 0, dark_mode: bool = True) -> QPixmap:
    """Render local Figma SVG to a crisp high-DPI QPixmap preserving aspect ratio."""
    path = icon_path(name)
    if not path.exists():
        return QPixmap()
    svg_text = path.read_text(encoding="utf-8")
    if not dark_mode and name != "google":
        svg_text = svg_text.replace('stroke="white"', 'stroke="#1B1E24"').replace(
            'fill="white"', 'fill="#1B1E24"'
        )
    renderer = QSvgRenderer(QByteArray(svg_text.encode("utf-8")))
    default_size = renderer.defaultSize()
    w = size if size > 0 else max(16, default_size.width())
    h = size if size > 0 else max(16, default_size.height())
    dpr = 2
    pm = QPixmap(w * dpr, h * dpr)
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, float(w), float(h)))
    painter.end()
    return pm


def load_svg_icon(name: str, size: int = 20, dark_mode: bool = True) -> QIcon:
    """Return a QIcon backed by the rendered Figma SVG."""
    return QIcon(load_svg_pixmap(name, size=size, dark_mode=dark_mode))
