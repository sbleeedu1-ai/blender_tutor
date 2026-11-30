"""The design guide for the helper app: the same colours, sizes and words as the Blender side.

Values live in one file, addon/blender_tutor/hud_style.py (docs/design_system.md); this module only loads that file
(it imports no bpy) and turns its (r, g, b, a) tuples into Qt colours. Fonts are the add-on's Pretendard files.
tests/test_hud_style.py fails when app/ writes its own hex colours.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

ADDON = Path(__file__).resolve().parent.parent / "addon" / "blender_tutor"
_spec = importlib.util.spec_from_file_location("blender_tutor_hud_style", ADDON / "hud_style.py")
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)

FONT_FILES = (ADDON / "fonts" / "Pretendard-Regular.otf", ADDON / "fonts" / "Pretendard-SemiBold.otf")
FAMILY = "Pretendard"
FRAME = S.BRAND  # 누를 곳 네모(메뉴·버튼 둘레): 주황. 물체 위에는 그리지 않는다(Blender 고름 색과 섞여서, design_system.md 3절)


def css(color: tuple) -> str:
    """(r, g, b, a) 0-1 -> 'rgba(r,g,b,a)' for Qt style sheets."""
    r, g, b, *a = color
    return f"rgba({round(r * 255)},{round(g * 255)},{round(b * 255)},{a[0] if a else 1:.3f})"


def qcolor(color: tuple):
    from PySide6.QtGui import QColor
    r, g, b, *a = color
    return QColor.fromRgbF(r, g, b, a[0] if a else 1.0)


def load_fonts() -> str:
    """Register Pretendard with Qt once; returns the family to use (the system font when the files are missing)."""
    from PySide6.QtGui import QFontDatabase
    families = []
    for path in FONT_FILES:
        if path.exists():
            families += QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(str(path)))
    return families[0] if families else ""


def style_sheet(family: str) -> str:
    """One style sheet for every helper surface (chat window, overlay dialog, question box, menu card)."""
    return f"""
* {{ font-family: '{family or FAMILY}'; color: {css(S.TEXT)}; }}
#surface, #chat {{ background: {css(S.GLASS)}; border: 1px solid {css(S.EDGE)}; border-radius: {S.RADIUS}px; }}
#stripe {{ background: {css(S.BRAND)}; border: none; border-radius: 0; }}
QScrollArea, #inner {{ background: transparent; border: none; }}
QLabel {{ background: transparent; font-size: {S.TEXT_BODY}px; }}
QLabel#path {{ color: {css(S.PATH_NOW)}; font-size: {S.TEXT_SMALL}px; font-weight: 600; }}
QLabel#dim {{ color: {css(S.PATH_DIM)}; font-size: {S.TEXT_SMALL}px; }}
QLabel#help {{ color: {css(S.MUTED)}; font-size: {S.TEXT_CARD}px; }}
QLabel#card {{ font-size: {S.TEXT_CARD}px; }}
QLabel#head {{ color: {css(S.PATH_DIM)}; font-size: {S.TEXT_SMALL}px; font-weight: 600; }}
QLabel#done {{ color: {css(S.DONE_GREEN)}; }}
QFrame#mine {{ background: {css(S.SECONDARY)}; border: 1px solid {css(S.SECONDARY_EDGE)}; border-radius: {S.RADIUS}px; }}
QFrame#helper {{ background: transparent; border: none; }}
QPushButton {{ background: {css(S.SECONDARY)}; color: {css(S.TEXT)}; border: 1px solid {css(S.SECONDARY_EDGE)};
              border-radius: {S.RADIUS}px; min-height: {S.BUTTON_H - 2}px; padding: 0 10px; font-size: {S.TEXT_SMALL + 1}px; }}
QPushButton:hover {{ border-color: {css(S.PATH_NOW)}; }}
QPushButton:disabled {{ color: {css(S.PATH_DIM)}; }}
QPushButton#primary {{ background: {css(S.BRAND)}; color: {css(S.INK)}; border: 1px solid {css(S.BRAND)}; font-weight: 700; }}
QPushButton#text {{ background: transparent; border: none; color: {css(S.PATH_NOW)}; padding: 0 4px; }}
QPushButton#text:hover {{ color: {css(S.TEXT)}; }}
QPushButton#unit, QPushButton#unit_done {{ background: transparent; border: none; text-align: left; padding: 1px 2px;
    font-size: {S.TEXT_CARD}px; color: {css(S.TEXT)}; }}
QPushButton#unit_done {{ color: {css(S.DONE_GREEN)}; }}
QPushButton#unit:hover, QPushButton#unit_done:hover {{ color: {css(S.BRAND)}; }}
QPushButton#icon {{ min-width: {S.BUTTON_H - 2}px; max-width: {S.BUTTON_H - 2}px; padding: 0; }}
QLineEdit, QPlainTextEdit {{ background: {css(S.BASE_SOLID)}; color: {css(S.TEXT)}; border: 1px solid {css(S.SECONDARY_EDGE)};
              border-radius: {S.RADIUS}px; padding: 4px 8px; font-size: {S.TEXT_BODY - 1}px; }}
QLineEdit:focus, QPlainTextEdit:focus {{ border-color: {css(S.BRAND)}; }}
QComboBox {{ background: {css(S.SECONDARY)}; color: {css(S.TEXT)}; border: 1px solid {css(S.SECONDARY_EDGE)}; border-radius: {S.RADIUS}px;
             padding: 2px 8px; combobox-popup: 0; }}
QComboBox QAbstractItemView {{ background: {css(S.BASE_SOLID)}; color: {css(S.TEXT)}; border: 1px solid {css(S.EDGE)};
             selection-background-color: {css(S.SECONDARY)}; selection-color: {css(S.TEXT)}; outline: 0; padding: 4px; }}
QMenu {{ background: {css(S.BASE_SOLID)}; color: {css(S.TEXT)}; border: 1px solid {css(S.EDGE)}; padding: 4px; }}
QMenu::item {{ padding: 4px 16px; }}
QMenu::item:selected {{ background: {css(S.SECONDARY)}; color: {css(S.TEXT)}; }}
QToolTip {{ background: {css(S.TIP_BG)}; color: {css(S.TEXT)}; border: 1px solid {css(S.EDGE)}; }}
QScrollBar:vertical {{ background: transparent; width: 6px; }}
QScrollBar::handle:vertical {{ background: {css(S.TRACK)}; border-radius: 3px; min-height: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: none; }}
"""
