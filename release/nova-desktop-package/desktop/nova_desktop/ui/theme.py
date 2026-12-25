"""Design System & Figma color tokens, glass presets, and Qt stylesheet builder."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtGui import QFont, QFontDatabase

from ..config import FONTS_DIR

_FONTS_LOADED = False


def ensure_inter_font_loaded() -> None:
    """Register bundled Inter variable font so UI typography matches Figma everywhere."""
    global _FONTS_LOADED
    if _FONTS_LOADED:
        return
    _FONTS_LOADED = True
    ttf = FONTS_DIR / "Inter-Variable.ttf"
    if ttf.exists():
        QFontDatabase.addApplicationFont(str(ttf))


@dataclass(frozen=True)
class ThemePalette:
    mode: str
    bg: str
    sidebar_bg: str
    sidebar_border: str
    card_bg: str
    card_hero_bg: str
    card_subtle_bg: str
    card_border: str
    divider: str
    text_primary: str
    text_secondary: str
    text_muted: str
    accent: str
    accent_solid: str
    accent_border: str
    btn_secondary_bg: str
    success: str
    warning: str
    danger: str
    input_bg: str
    pill_bg: str
    pill_border: str


def build_palette(theme: str = "dark", glass_effect: str = "Medium") -> ThemePalette:
    """Return exact Figma tokens modulated by Dark/Light mode and Glass intensity."""
    is_dark = theme.lower() != "light"
    glass_map_dark = {
        "Light": ("rgba(255, 255, 255, 0.06)", "rgba(255, 255, 255, 0.08)", "rgba(255, 255, 255, 0.20)"),
        "Medium": ("rgba(255, 255, 255, 0.10)", "rgba(255, 255, 255, 0.12)", "rgba(255, 255, 255, 0.28)"),
        "Bold": ("rgba(255, 255, 255, 0.16)", "rgba(255, 255, 255, 0.20)", "rgba(255, 255, 255, 0.38)"),
        "Off": ("#12161F", "#181D29", "#232A38"),
    }
    glass_map_light = {
        "Light": ("rgba(255, 255, 255, 0.55)", "rgba(255, 255, 255, 0.65)", "rgba(255, 255, 255, 0.85)"),
        "Medium": ("rgba(255, 255, 255, 0.72)", "rgba(255, 255, 255, 0.82)", "#FFFFFF"),
        "Bold": ("rgba(255, 255, 255, 0.88)", "rgba(255, 255, 255, 0.94)", "#FFFFFF"),
        "Off": ("#FFFFFF", "#FFFFFF", "#E1E5EB"),
    }
    if is_dark:
        card_bg, hero_bg, border = glass_map_dark.get(glass_effect, glass_map_dark["Medium"])
        return ThemePalette(
            mode="dark",
            bg="#05060A",
            sidebar_bg="rgba(255, 255, 255, 0.06)",
            sidebar_border="rgba(255, 255, 255, 0.18)",
            card_bg=card_bg,
            card_hero_bg=hero_bg,
            card_subtle_bg="rgba(255, 255, 255, 0.08)",
            card_border=border,
            divider="rgba(255, 255, 255, 0.14)",
            text_primary="#FFFFFF",
            text_secondary="rgba(255, 255, 255, 0.74)",
            text_muted="rgba(255, 255, 255, 0.58)",
            accent="#3A46E6",
            accent_solid="rgba(58, 70, 230, 0.92)",
            accent_border="rgba(255, 255, 255, 0.40)",
            btn_secondary_bg="rgba(255, 255, 255, 0.12)",
            success="#3DD68C",
            warning="#F5B73D",
            danger="#FF5C6C",
            input_bg="rgba(255, 255, 255, 0.10)",
            pill_bg="rgba(10, 12, 18, 0.86)",
            pill_border="rgba(255, 255, 255, 0.24)",
        )

    card_bg, hero_bg, border = glass_map_light.get(glass_effect, glass_map_light["Medium"])
    return ThemePalette(
        mode="light",
        bg="#F5F6FB",
        sidebar_bg="rgba(255, 255, 255, 0.65)",
        sidebar_border="#E1E5EB",
        card_bg=card_bg,
        card_hero_bg=hero_bg,
        card_subtle_bg="rgba(240, 242, 245, 0.80)",
        card_border=border,
        divider="#E1E5EB",
        text_primary="#1B1E24",
        text_secondary="#5B6475",
        text_muted="#6E7787",
        accent="#1F6FEB",
        accent_solid="rgba(58, 70, 230, 0.92)",
        accent_border="rgba(255, 255, 255, 0.65)",
        btn_secondary_bg="rgba(255, 255, 255, 0.72)",
        success="#1A9B5E",
        warning="#B97A00",
        danger="#D1313F",
        input_bg="rgba(255, 255, 255, 0.85)",
        pill_bg="rgba(18, 22, 31, 0.92)",
        pill_border="rgba(255, 255, 255, 0.28)",
    )


def build_app_stylesheet(p: ThemePalette) -> str:
    """Return global QSS matching Figma typography, spacing, borders, and controls."""
    return f"""
    QWidget {{
        font-family: "Inter", "Segoe UI", sans-serif;
        color: {p.text_primary};
    }}
    QScrollArea, QScrollArea > QWidget, QScrollArea > QWidget > QWidget, QStackedWidget {{
        background: transparent;
        border: none;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 6px;
        margin: 4px 0;
    }}
    QScrollBar::handle:vertical {{
        background: {p.divider};
        border-radius: 3px;
        min-height: 24px;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    #SidebarPanel {{
        background: {p.sidebar_bg};
        border-right: 1px solid {p.sidebar_border};
    }}
    #AuthRightPanel {{
        background: {p.card_subtle_bg};
        border-left: 1px solid {p.sidebar_border};
    }}
    QFrame[glassCard="true"] {{
        background: {p.card_bg};
        border: 1px solid {p.card_border};
        border-radius: 26px;
    }}
    QFrame[glassHero="true"] {{
        background: {p.card_hero_bg};
        border: 1px solid {p.card_border};
        border-radius: 32px;
    }}
    QFrame[glassSubtle="true"] {{
        background: {p.card_subtle_bg};
        border: 1px solid {p.card_border};
        border-radius: 22px;
    }}
    QFrame[glassInner="true"] {{
        background: {p.card_subtle_bg};
        border: 1px solid {p.card_border};
        border-radius: 20px;
    }}
    QFrame[dividerLine="true"] {{
        background: {p.divider};
        border: none;
        min-height: 1px;
        max-height: 1px;
    }}
    QPushButton {{
        outline: none;
    }}
    QPushButton[navBtn="true"] {{
        background: transparent;
        border: 1px solid transparent;
        border-radius: 16px;
        padding: 10px 14px;
        text-align: left;
        font-size: 14px;
        font-weight: 500;
        color: {p.text_secondary};
    }}
    QPushButton[navBtn="true"]:hover {{
        background: {p.card_subtle_bg};
        color: {p.text_primary};
    }}
    QPushButton[navBtn="true"][active="true"] {{
        background: transparent;
        border: 1px solid transparent;
        font-weight: 600;
        color: {p.text_primary};
    }}
    QPushButton[navBtn="true"][active="true"]:hover {{
        background: transparent;
    }}
    QPushButton[primaryBtn="true"] {{
        background: {p.accent_solid};
        border: 1px solid {p.accent_border};
        border-radius: 22px;
        padding: 10px 20px;
        font-size: 14px;
        font-weight: 600;
        color: #FFFFFF;
    }}
    QPushButton[primaryBtn="true"]:hover {{
        background: #4652F0;
    }}
    QPushButton[secondaryBtn="true"] {{
        background: {p.btn_secondary_bg};
        border: 1px solid {p.card_border};
        border-radius: 22px;
        padding: 10px 20px;
        font-size: 14px;
        font-weight: 600;
        color: {p.text_primary};
    }}
    QPushButton[secondaryBtn="true"]:hover {{
        background: {p.card_bg};
    }}
    QPushButton[pillSm="true"] {{
        border-radius: 18px;
        padding: 6px 16px;
        font-size: 13px;
    }}
    QPushButton[pillLg="true"], QPushButton[pillLg="true"]:hover {{
        border-radius: 26px;
        padding: 12px 22px;
    }}
    QPushButton[chipBtn="true"] {{
        background: {p.card_bg};
        border: 1px solid {p.card_border};
        border-radius: 18px;
        padding: 7px 14px;
        font-size: 13px;
        font-weight: 500;
        color: {p.text_primary};
    }}
    QPushButton[chipBtn="true"]:hover {{
        background: {p.btn_secondary_bg};
    }}
    QPushButton[segBtn="true"] {{
        background: transparent;
        border: none;
        border-radius: 14px;
        min-height: 28px;
        padding: 4px 12px;
        font-size: 12px;
        font-weight: 500;
        color: {p.text_secondary};
    }}
    QPushButton[segBtn="true"][active="true"] {{
        background: {p.accent_solid};
        border: 1px solid {p.accent_border};
        font-weight: 600;
        color: #FFFFFF;
    }}
    QPushButton[googleBtn="true"] {{
        background: #FFFFFF;
        border: 1px solid #E1E5EB;
        border-radius: 28px;
        padding: 14px 22px;
        font-size: 14px;
        font-weight: 600;
        color: #12161C;
    }}
    QPushButton[googleBtn="true"]:hover {{
        background: #F4F6FA;
    }}
    QLineEdit, QTextEdit, QComboBox {{
        background: {p.input_bg};
        border: 1px solid {p.card_border};
        border-radius: 16px;
        padding: 7px 14px;
        min-height: 22px;
        font-size: 14px;
        color: {p.text_primary};
    }}
    QLineEdit:focus, QTextEdit:focus {{
        border: 1px solid {p.accent};
    }}
    QProgressBar {{
        background: rgba(211, 228, 242, 0.88);
        border: none;
        border-radius: 5px;
        height: 10px;
        text-align: center;
        color: transparent;
    }}
    QProgressBar::chunk {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0B45E0, stop:1 #2E8AD8);
        border-radius: 5px;
    }}
    QDialog {{
        background: {p.bg};
        color: {p.text_primary};
    }}
    """
