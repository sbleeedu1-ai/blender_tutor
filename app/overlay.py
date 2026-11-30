"""Everything the helper shows over Blender (11-30 사용자: "블렌더 안에 있는건 죄다 빼라 … 다 밖에서 블렌더 위에 그리는거").

The add-on (addon/blender_tutor/outside.py) sends a view every time something changes: Blender's window, the
free part of the main 3D view ("host"), the boxes to frame, the follow-along step, courses and curriculum.
This module draws, on top of Blender's window:

- Layer: click-through, the size of Blender's window: orange frames around what to press, the character.
- Dialog: bottom centre of the 3D view, like a visual-novel box (11-26 시안): path, instruction, the latest
  answer (two lines, rest via [전체 ▸]), buttons, progress bar. It never takes the keyboard.
- Ask: the question box right above the dialog, with three quick buttons. Korean input works here (Qt).
- Folded: the circle at the bottom right of the 3D view, with the character; orange dot for unseen guidance.
- Card: [ⓘ] details of the step, or [☰] courses and curriculum, above the dialog.

After any press the keyboard goes back to Blender (screen.activate), so the next G or S reaches Blender.
The overlay hides when Blender is not in front, when the view is older than STALE seconds, or when Blender's
window cannot be found (a frame in the wrong place is worse than none).
"""

from __future__ import annotations

import base64
import html
import json
import math
import os
import re
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QDesktopServices,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QImage,
    QPainter,
    QPen,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app import macapi, screen
from app.chat import append_recommendation, data_dir, recommend_course
from app.hud import FRAME, S, css, qcolor
from app.window_rules import Place, Screen, needs_move
from app.window_rules import place as where_to

STALE = 5.0           # seconds without a view from Blender before the overlay hides
PLACE_EVERY = 150     # ms between following Blender's window
DIALOG_MAX_W = 760    # points
MARGIN = 16           # from the 3D view's edges
OVERLAY_STATE = "overlay.json"
MANUAL = "https://docs.blender.org/manual/en/5.2/"
FLAGS = Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.NoDropShadowWindowHint


def dialog_spot(
    host: tuple[float, float, float, float],
    offset: tuple[float, float] | None,
    size: tuple[float, float],
    bounds: tuple[float, float, float, float],
    above: float = 0.0,
) -> tuple[int, int]:
    """Dialog top-left (x, y) in screen points from host (x, y, w, h) and relative offset (rx, ry), clamped to bounds.
    offset=None places it at the default bottom centre of host. rx is dialog centre / host width; ry is dialog bottom /
    host height. above reserves vertical room above the dialog (e.g. the question box) inside bounds."""
    hx, hy, hw, hh = host
    w, h = size
    bx, by, bw, bh = bounds
    if offset is None:
        x = hx + (hw - w) / 2
        y = hy + hh - h - MARGIN
    else:
        rx, ry = offset
        x = hx + rx * hw - w / 2
        y = hy + ry * hh - h
    lo_x, hi_x = bx + MARGIN, bx + bw - w - MARGIN
    if lo_x <= hi_x:
        x = min(max(x, lo_x), hi_x)
    else:
        x = min(max(bx + (bw - w) / 2, bx), max(bx, bx + bw - w))
    lo_y, hi_y = by + MARGIN + above, by + bh - h - MARGIN
    if lo_y <= hi_y:
        y = min(max(y, lo_y), hi_y)
    else:
        lo2, hi2 = by + above, by + bh - h
        y = min(max(y, lo2), hi2) if lo2 <= hi2 else max(by, hi2)
    return round(x), round(y)


def dialog_ratio(
    host: tuple[float, float, float, float],
    pos: tuple[float, float],
    size: tuple[float, float],
) -> tuple[float, float]:
    """Dialog top-left (x, y) -> relative (rx, ry) inside host (x, y, w, h): centre x / host w, bottom y / host h."""
    hx, hy, hw, hh = host
    x, y = pos
    w, h = size
    rx = (x + w / 2 - hx) / hw if hw > 0 else 0.5
    ry = (y + h - hy) / hh if hh > 0 else 1.0
    return (rx, ry)


def _read_overlay_json(path: Path) -> dict:
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_overlay_json(path: Path, updates: dict) -> None:
    data = _read_overlay_json(path)
    data.update(updates)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError:
        pass


def load_offset(path: Path) -> tuple[float, float] | None:
    """Read saved dialog offset (rx, ry) from overlay.json; None when missing, reset or unreadable."""
    pair = _read_overlay_json(path).get("dialog")
    if isinstance(pair, list) and len(pair) == 2:
        rx, ry = pair
        if (isinstance(rx, (int, float)) and not isinstance(rx, bool)
                and isinstance(ry, (int, float)) and not isinstance(ry, bool)
                and math.isfinite(rx) and math.isfinite(ry)):
            return (float(rx), float(ry))
    return None


def save_offset(path: Path, offset: tuple[float, float] | None) -> None:
    """Persist dialog offset (rx, ry) or None to overlay.json on the local machine."""
    val = [round(offset[0], 6), round(offset[1], 6)] if offset is not None else None
    _write_overlay_json(path, {"dialog": val})


def load_chat_hidden(path: Path) -> bool:
    """Read saved conversation strip hidden state from overlay.json."""
    return bool(_read_overlay_json(path).get("chat_hidden", False))


def save_chat_hidden(path: Path, hidden: bool) -> None:
    """Persist conversation strip hidden state to overlay.json."""
    _write_overlay_json(path, {"chat_hidden": bool(hidden)})


def _top(widget: QWidget, focus: bool = False, through: bool = False) -> None:
    flags = FLAGS | (Qt.WindowTransparentForInput if through else Qt.WindowType(0))
    if not focus:
        flags |= Qt.WindowDoesNotAcceptFocus
    widget.setWindowFlags(flags)
    widget.setAttribute(Qt.WA_TranslucentBackground)
    widget.setAttribute(Qt.WA_ShowWithoutActivating, not focus)
    widget.setAttribute(Qt.WA_MacAlwaysShowToolWindow)  # Mac hides tool windows while the app is not in front


def paint_box(widget: QWidget, stripe: bool = True) -> None:
    """The one HUD box (design_system.md 2절): #1D1D1D 93%, 1px #404040, radius 4, orange stripe on the left."""
    p = QPainter(widget)
    p.setRenderHint(QPainter.Antialiasing)
    r = QRectF(widget.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
    p.setPen(QPen(qcolor(S.EDGE), 1))
    p.setBrush(qcolor(S.GLASS))
    p.drawRoundedRect(r, S.RADIUS, S.RADIUS)
    if stripe:
        p.setPen(Qt.NoPen)
        p.setBrush(qcolor(S.BRAND))
        p.drawRect(QRectF(1, 1, S.STRIPE, widget.height() - 2))
    p.end()


class Box(QWidget):
    def __init__(self, stripe: bool = True):
        super().__init__()
        self.stripe = stripe

    def paintEvent(self, _):
        paint_box(self, self.stripe)


# --- icons: Tabler Icons 3.19 (MIT, app/icons/LICENSE), outline; orange primary buttons use the filled ones ----------

ICONS = Path(__file__).resolve().parent / "icons"
_renderers: dict = {}


def draw_icon(p: QPainter, kind: str, r: QRectF, color, fill: bool = False) -> None:
    """Paint app/icons/<kind>.svg (or <kind>-fill.svg) into r, tinted with color."""
    name = f"{kind}-fill" if fill and (ICONS / f"{kind}-fill.svg").exists() else kind
    key = (name, color.name(QColor.HexArgb))
    if key not in _renderers:
        path = ICONS / f"{name}.svg"
        if not path.exists():
            return
        svg = path.read_text(encoding="utf-8").replace("currentColor", color.name())
        if color.alphaF() < 1:
            svg = svg.replace("<svg", f'<svg opacity="{color.alphaF():.3f}"', 1)
        _renderers[key] = QSvgRenderer(QByteArray(svg.encode()))
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    _renderers[key].render(p, r)
    p.restore()


class Glyph(QWidget):
    """A small icon on its own (the mouse beside a mouse step)."""

    def __init__(self, kind: str, size: int = S.TEXT_BODY + 6):
        super().__init__()
        self.kind = kind
        self.setFixedSize(size, size)
        self.hide()

    def paintEvent(self, _):
        p = QPainter(self)
        draw_icon(p, self.kind, QRectF(self.rect()), qcolor(S.PATH_NOW))
        p.end()


class IconButton(QPushButton):
    """A button that shows a drawn icon (and optional short text); the tooltip holds the word."""

    def __init__(self, kind: str, tip: str, text: str = "", primary: bool = False, fg: tuple | None = None):
        super().__init__(text)
        self.kind = kind
        self.dot = False  # small orange indicator dot (e.g. unread answer while conversation is hidden)
        self.active_tint = False
        self.fg_color = fg
        self.setToolTip(tip)
        self.setObjectName("primary" if primary else ("icon" if not text else ""))
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.PointingHandCursor)
        if text:
            self.setStyleSheet(f"padding-left: {S.BUTTON_H - 4}px;")
        elif primary:
            self.setFixedWidth(round(S.BUTTON_H * 1.8))  # the one orange button: a little wider than the others

    def set_dot(self, on: bool) -> None:
        if self.dot != bool(on):
            self.dot = bool(on)
            self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        h = self.height()
        size = h * 0.5
        r = QRectF((self.width() - size) / 2 if not self.text() else 9, (h - size) / 2, size, size)
        primary = self.objectName() == "primary"
        color = self.fg_color if self.fg_color is not None else (S.INK if primary else (S.BRAND if self.active_tint else S.PATH_NOW))
        draw_icon(p, self.kind, r, qcolor(color), fill=primary)
        if self.dot:
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            p.setBrush(qcolor(S.BRAND))
            p.drawEllipse(QRectF(self.width() - 9, 3, 6, 6))
        p.end()


def text_button(text: str, tip: str = "") -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("text")
    b.setToolTip(tip)
    b.setFocusPolicy(Qt.NoFocus)
    b.setCursor(Qt.PointingHandCursor)
    return b


def label(text: str = "", name: str = "", wrap: bool = True, rich: bool = False) -> QLabel:
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    w.setWordWrap(wrap)
    w.setTextFormat(Qt.RichText if rich else Qt.PlainText)
    return w


_keycap_cache: dict[tuple[str, int, bool, str], tuple[str, int, int]] = {}


def keycap_metrics(key: str, font_px: int = S.TEXT_BODY) -> tuple[QFont, int, int]:
    """(font, width, height) in logical points for a raised keycap."""
    font = QFont(QApplication.font().family())
    font.setPixelSize(font_px)
    font.setWeight(QFont.DemiBold)
    tw = QFontMetrics(font).horizontalAdvance(key)
    pad_x = 6
    w = max(tw + 2 * pad_x + 2, font_px + 10)
    h = max(round(font_px * 1.35) + S.CAP_BOTTOM, 19 + S.CAP_BOTTOM)
    return font, w, h


def paint_keycap(p: QPainter, rect: QRectF, key: str, font: QFont, active: bool = True) -> None:
    """Raised keycap matching addon/blender_tutor/practice.py _keycap: rounded dark box, light border,
    and a 2-3px orange (active) or dim (inactive) bottom edge."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    p.setPen(Qt.NoPen)
    bottom = S.CAP_BOTTOM
    r = S.RADIUS
    # 1. Bottom raised edge shifted down by `bottom` so no orange bleeds around top corners
    bottom_rect = QRectF(rect.x(), rect.y() + bottom, rect.width(), rect.height() - bottom)
    p.setBrush(qcolor(S.BRAND if active else S.CAP_LINE_OFF))
    p.drawRoundedRect(bottom_rect, r, r)
    # 2. Light border around the keycap face
    face_outer = QRectF(rect.x(), rect.y(), rect.width(), rect.height() - bottom)
    p.setBrush(qcolor(S.CAP_EDGE))
    p.drawRoundedRect(face_outer, r, r)
    # 3. Dark keycap face inset by 1px
    face_inner = face_outer.adjusted(1, 1, -1, -1)
    p.setBrush(qcolor(S.CAP_FACE))
    p.drawRoundedRect(face_inner, max(1, r - 1), max(1, r - 1))
    # 4. Crisp bold white key text
    p.setFont(font)
    p.setPen(qcolor(S.CAP_TEXT))
    p.drawText(face_outer, Qt.AlignCenter, key)
    p.restore()


def _keycap_png(key: str, font_px: int = S.TEXT_BODY, active: bool = True) -> tuple[str, int, int]:
    """2x Retina PNG data URI payload (base64, logical_w, logical_h) for inline QLabel rich text."""
    family = QApplication.font().family()
    cache_key = (key, font_px, active, family)
    cached = _keycap_cache.get(cache_key)
    if cached is not None:
        return cached
    font, w, h = keycap_metrics(key, font_px)
    pad_l, pad_r = 1, 3  # breathing room beside adjacent Korean particles (matches practice.py _draw_line)
    scale = 2
    img = QImage((w + pad_l + pad_r) * scale, h * scale, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.scale(scale, scale)
    paint_keycap(p, QRectF(pad_l, 0, w, h), key, font, active)
    p.end()
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    out = (base64.b64encode(bytes(buf.data())).decode("ascii"), w + pad_l + pad_r, h)
    _keycap_cache[cache_key] = out
    return out


class Keycap(QWidget):
    """Standalone raised keycap badge (beside operation rows in the detail card)."""

    def __init__(self, key: str, active: bool = True, font_px: int = S.TEXT_SMALL):
        super().__init__()
        self.key, self.active, self.font_px = key, active, font_px
        self._font, w, h = keycap_metrics(key, font_px)
        self.setFixedSize(w, h)

    def paintEvent(self, _):
        p = QPainter(self)
        paint_keycap(p, QRectF(self.rect()), self.key, self._font, self.active)
        p.end()


def keycap_html(line: str, key: str | None, font_px: int = S.TEXT_BODY, active: bool = True) -> str:
    """The instruction with the first appearance of the step's key drawn as a raised keycap (as the Blender side did)."""
    text = html.escape(line)
    if key and key in line:
        if QApplication.instance() is not None:
            b64, w, h = _keycap_png(key, font_px, active)
            cap = (f'<img src="data:image/png;base64,{b64}" width="{w}" height="{h}" '
                   f'alt="{html.escape(key)}" style="vertical-align: middle;">')
        else:
            edge = css(S.BRAND if active else S.CAP_LINE_OFF)
            cap = (f"<span style='background:{css(S.CAP_FACE)}; color:{css(S.CAP_TEXT)}; "
                   f"border:1px solid {css(S.CAP_EDGE)}; border-bottom:{S.CAP_BOTTOM}px solid {edge}; "
                   f"border-radius:{S.RADIUS}px; font-weight:600;'>&nbsp;{html.escape(key)}&nbsp;</span>")
        text = text.replace(html.escape(key), cap, 1)
    return text


def short_lines(text: str, limit: int = S.ANSWER_CHARS) -> tuple[str, bool]:
    """The dialog shows only the answer's first step, one short sentence (11-30 user: "뭐 저리 길어?");
    the rest is behind [전체 ▸]. Returns (shown, more to read)."""
    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    lines = [ln for ln in lines if not ln.startswith("#")] or lines
    if not lines:
        return "", False
    first = re.sub(r"^(\d+[.)]|[-*•])\s*", "", lines[0]).replace("**", "").replace("`", "")
    sentence = re.split(r"(?<=[.!?])\s+", first, maxsplit=1)[0]
    more = len(lines) > 1 or sentence != first
    if len(sentence) > limit:
        sentence, more = sentence[: limit - 1].rstrip() + "…", True
    return sentence, more


class Bar(QWidget):
    """The progress bar in sections (11-26 R3): done steps light, the current one orange, the rest dim."""

    def __init__(self):
        super().__init__()
        self.groups: list = []
        self.setFixedHeight(S.BAR_H + 2)

    def paintEvent(self, _):
        if not self.groups:
            return
        p = QPainter(self)
        cells = sum(len(g) for g in self.groups)
        gap, group_gap = 4, 10
        width = (self.width() - gap * (cells - len(self.groups)) - group_gap * (len(self.groups) - 1)) / max(cells, 1)
        x = 0.0
        for gi, group in enumerate(self.groups):
            for state, _fill in group:
                color = {"done": S.DONE_CELL, "now": S.BRAND}.get(state, S.TRACK)
                p.fillRect(QRectF(x, 1, width, S.BAR_H), qcolor(color))
                x += width + gap
            x += group_gap - gap if gi < len(self.groups) - 1 else 0
        p.end()


# --- the click-through layer ------------------------------------------------------------------------

BUDDY_PX = 3  # one cell of the pixel character
BUDDY = 14 * BUDDY_PX  # the character is a square this wide
GAP = 8


def _area(a: QRectF) -> float:
    return max(0.0, a.width()) * max(0.0, a.height())


def _covered(r: QRectF, others) -> float:
    """Share of r (0-1) that lies on any of the others."""
    whole = _area(r) or 1.0
    return min(1.0, sum(_area(r.intersected(o)) for o in others) / whole)


MENU_W, MENU_H = 210, 520  # room an opened header menu takes under its button (points, Blender 5.2.4 Mac measured ~190-210pt)
SUBMENU_W = 210            # approximate width of a nested submenu in points
MENU_ROW_H = 21            # approximate height of one Blender menu row in points
HEADER_H = 28              # approximate Blender header (menu bar) height in points
GIZMO_W, GIZMO_H = 120, 120    # 3D Viewport top-right axis gizmo zone (design_system.md 8절: 110 + pad)
NAV_W, NAV_H = 56, 260         # 3D Viewport top-right navigation buttons (zoom/pan/camera/grid: 52 + pad)
DODGE_SECONDS = 0.20           # light 0.2s hop when dodging an unrelated open menu
DODGE_HOP = 6.0                # subtle upward arc in points during dodge


def _eul_reul(name: str) -> str:
    """Attach Korean object particle 을/를 naturally to an English or Korean menu name."""
    s = name.strip()
    if not s:
        return ""
    last = s[-1]
    code = ord(last)
    if 0xAC00 <= code <= 0xD7A3:
        return s + ("을" if (code - 0xAC00) % 28 else "를")
    low = s.lower()
    # English menu names ending in a spoken final consonant sound in Korean loanword pronunciation
    if low.endswith(("file", "scale", "tool", "panel", "all", "transform", "origin", "join", "snap", "mirror", "bevel", "inset", "align", "selection", "navigation", "collection")):
        return s + "을"
    return s + "를"


def wrong_menu_say(expected: str) -> str:
    """Bubble message when the learner opens a menu unrelated to the current step."""
    if expected:
        return S.WRONG_MENU_SAY.format(target=_eul_reul(expected))
    return "이 메뉴가 아니에요"


def menu_next_say(next_label: str) -> str:
    """Bubble message while pointing beside the highlighted item inside an open target menu."""
    if next_label:
        return S.MENU_NEXT_SAY.format(target=_eul_reul(next_label))
    return S.POINT_SAY


def view3d_reserved_rects(host: QRectF) -> list[QRectF]:
    """3D Viewport top-right axis gizmo and navigation button strip to keep the character off."""
    if host.width() < 200 or host.height() < 160:
        return []
    gw = min(float(GIZMO_W), host.width() * 0.25)
    gh = min(float(GIZMO_H), host.height() * 0.35)
    nw = min(float(NAV_W), host.width() * 0.15)
    nh = min(float(NAV_H), host.height() * 0.65)
    return [
        QRectF(host.right() - gw, host.top(), gw, gh),
        QRectF(host.right() - nw, host.top(), nw, nh),
    ]


def header_rect(host: QRectF, bounds: QRectF) -> QRectF:
    """Blender topbar + 3D Viewport header bar strip so the character and bubble never cover menu labels."""
    top_gap = max(0.0, host.top() - bounds.top())
    h = top_gap + float(HEADER_H)
    return QRectF(bounds.left(), bounds.top(), bounds.width(), h)


def menu_rects(
    target: QRectF,
    menu_row: int | None,
    menu_rows: int,
    bounds: QRectF,
    depth: int = 0,
) -> tuple[QRectF, QRectF]:
    """(menu_rect, highlight_rect) for an opened header menu (or nested submenu at depth >= 1) under target."""
    mh = min(MENU_H, max(120.0, menu_rows * MENU_ROW_H + 16.0)) if menu_rows > 0 else float(MENU_H)
    mw = min(float(SUBMENU_W if depth > 0 else MENU_W), max(140.0, bounds.width() - 2 * MARGIN))
    if depth > 0:
        parent_w = min(float(MENU_W), max(140.0, bounds.width() - 2 * MARGIN))
        base_x = min(max(target.left(), bounds.left()), max(bounds.left(), bounds.right() - parent_w))
        mx = base_x + parent_w + (depth - 1) * SUBMENU_W
        if mx + mw > bounds.right():
            mx = max(bounds.left(), base_x - mw)
        my = min(target.bottom() + 24.0 * depth, max(bounds.top(), bounds.bottom() - mh))
    else:
        mx = min(max(target.left(), bounds.left()), max(bounds.left(), bounds.right() - mw))
        my = target.bottom()
    if my + mh > bounds.bottom():
        mh = max(80.0, bounds.bottom() - my)
    menu_rect = QRectF(mx, my, mw, mh)
    if menu_row is not None and menu_row >= 0:
        hy = min(menu_rect.top() + 8.0 + menu_row * MENU_ROW_H, max(menu_rect.top(), menu_rect.bottom() - MENU_ROW_H))
    else:
        hy = menu_rect.top() + min(mh * 0.35, max(0.0, mh - MENU_ROW_H))
    highlight_rect = QRectF(menu_rect.left(), hy, menu_rect.width(), min(float(MENU_ROW_H), menu_rect.height()))
    return menu_rect, highlight_rect


def wrong_menu_rect(
    target: QRectF,
    cursor: QPointF | None,
    menu_rows: int,
    bounds: QRectF,
) -> QRectF:
    """Estimated rectangle of an unrelated popup menu opened near the cursor (or header)."""
    mh = min(MENU_H, max(120.0, menu_rows * MENU_ROW_H + 16.0)) if menu_rows > 0 else float(MENU_H)
    mw = min(float(MENU_W), max(140.0, bounds.width() - 2 * MARGIN))
    if cursor is not None and bounds.contains(cursor):
        mx = min(max(cursor.x() - 28.0, bounds.left()), max(bounds.left(), bounds.right() - mw))
        top_min = target.bottom() if cursor.y() <= target.bottom() + 8.0 else bounds.top() + HEADER_H
        my = min(max(cursor.y(), top_min), max(bounds.top(), bounds.bottom() - mh))
    else:
        mx = min(max(target.left(), bounds.left()), max(bounds.left(), bounds.right() - mw))
        my = target.bottom()
    if my + mh > bounds.bottom():
        mh = max(80.0, bounds.bottom() - my)
    return QRectF(mx, my, mw, mh)


def occluded_surfaces(
    highlight: QRectF,
    menu_rect: QRectF,
    surfaces: dict[str, QRectF],
    exact_row: bool = True,
) -> set[str]:
    """Names of overlay surfaces that cover the open menu's blue highlight (or the whole menu when row is unknown)."""
    region = highlight if exact_row else menu_rect
    return {name for name, rect in surfaces.items() if rect.intersects(region)}


def _bubble_candidates(x: float, y: float, tw: float, th: float, bounds: QRectF) -> list[tuple[float, float, bool, bool, float]]:
    """(bx, by, bubble_left, bubble_below, bias) candidates around a character at (x, y)."""
    if not tw or not th:
        return [(x + BUDDY + GAP, y, False, False, 0.0)]
    below_x = min(max(x + (BUDDY - tw) / 2, bounds.left() + GAP), max(bounds.left() + GAP, bounds.right() - GAP - tw))
    return [
        (x + BUDDY + GAP, y, False, False, 0.0),
        (x - GAP - tw, y, True, False, 5.0),
        (below_x, y + BUDDY + GAP, False, True, 12.0),  # fallback below when sides overlap header or target frame
    ]


def place_buddy(
    target: QRectF,
    host: QRectF,
    bounds: QRectF,
    blocks=(),
    avoid=(),
    bubble=(0.0, 0.0),
    menu_rect: QRectF | None = None,
    wrong_menu: bool = False,
) -> dict:
    """Where the character stands beside an orange frame (or outside an open Blender menu), chosen by score (lower is
    better; 11-30 user: it got stuck on edges and its bubble hid values).
    - Avoids 3D Viewport top-right axis gizmo and navigation buttons.
    - Keeps the speech bubble off the Blender header bar and target orange frame (placing below when sides collide).
    - When menu_rect is given:
      * normal menu: steps cleanly outside the menu (right first, aligned with the highlighted row).
      * wrong_menu: dodges outside menu_rect (above or nearest free side) if overlapping.
    Returns {"x", "y", "bubble_left", "bubble_below", "bubble_x", "bubble_y", "score", "why"}."""
    tw, th = bubble
    cx, cy = target.center().x(), target.center().y()
    reserved = view3d_reserved_rects(host)
    hdr = header_rect(host, bounds)

    if menu_rect is not None and not wrong_menu:
        # Open target Blender menu: step cleanly outside the menu (right side first, aligned with the highlighted row)
        y_row = min(max(cy - BUDDY / 2, bounds.top() + GAP), max(bounds.top() + GAP, bounds.bottom() - GAP - BUDDY))
        candidates = [
            (menu_rect.right() + GAP, y_row, False, 0.0),
            (menu_rect.left() - GAP - BUDDY, y_row, True, 80.0),
        ]
        all_blocks = [*blocks, menu_rect]
        best = None
        for x, y, left, side_bias in candidates:
            me = QRectF(x, y, BUDDY, BUDDY)
            bx = x - GAP - tw if left else x + BUDDY + GAP
            by = y
            talk = QRectF(bx, by, tw, th) if tw else QRectF()
            parts = [me] + ([talk] if tw else [])
            why = []
            score = side_bias
            if any(q.intersects(menu_rect) for q in parts):
                score += 5000.0
                why.append("메뉴 가림")
            hit = max(_covered(q, all_blocks) for q in parts)
            if hit:
                score += 1000 * hit
                why.append("테두리 가림")
            giz = max(_covered(q, reserved) for q in parts) if reserved else 0.0
            if giz:
                score += 600 * giz
                why.append("기즈모·내비 가림")
            over = max(_covered(q, avoid) for q in parts)
            if over:
                score += 400 * over
                why.append("대화창·카드 가림")
            if any(1 - _covered(q, [bounds]) > 0.01 for q in parts):
                score += 2000.0
                why.append("창 밖")
            if best is None or score < best["score"]:
                best = {"x": x, "y": y, "bubble_left": left, "bubble_below": False,
                        "bubble_x": bx, "bubble_y": by, "score": round(score, 1), "why": why}
        return best

    raw = [(cx - BUDDY / 2, target.bottom() + GAP), (cx - BUDDY / 2, target.top() - GAP - BUDDY),
           (target.left() - GAP - BUDDY, cy - BUDDY / 2), (target.right() + GAP, cy - BUDDY / 2),
           (cx - BUDDY / 2, hdr.bottom() + GAP),
           (target.left() - GAP - BUDDY, hdr.bottom() + GAP),
           (target.right() + GAP, hdr.bottom() + GAP)]
    if reserved:  # extra clear spots beside/below the top-right gizmo & nav strip when target sits near the right edge
        raw += [
            (host.right() - GIZMO_W - GAP - BUDDY, max(hdr.bottom() + GAP, cy - BUDDY / 2)),
            (host.right() - NAV_W - GAP - BUDDY, min(host.bottom() - GAP - BUDDY, host.top() + NAV_H + GAP)),
        ]
    if wrong_menu and menu_rect is not None:
        # Dodge candidates strictly outside the unrelated open menu and below the header bar
        dodge_y = max(hdr.bottom() + GAP, min(menu_rect.top() + GAP, bounds.bottom() - GAP - BUDDY))
        raw += [
            (menu_rect.right() + GAP, dodge_y),
            (menu_rect.left() - GAP - BUDDY, dodge_y),
            (min(max(cx - BUDDY / 2, bounds.left() + GAP), bounds.right() - GAP - BUDDY), menu_rect.bottom() + GAP),
            (min(max(cx - BUDDY / 2, bounds.left() + GAP), bounds.right() - GAP - BUDDY),
             max(bounds.top() + GAP, menu_rect.top() - GAP - BUDDY)),
        ]
    inner = host.adjusted(GAP, GAP, -GAP - BUDDY, -GAP - BUDDY)
    spots = raw + [(min(max(x, inner.left()), inner.right()), min(max(y, inner.top()), inner.bottom())) for x, y in raw]
    best = None
    all_blocks = [*blocks, target]
    for x, y in spots:
        me = QRectF(x, y, BUDDY, BUDDY)
        for bx, by, left, below, b_bias in _bubble_candidates(x, y, tw, th, bounds):
            talk = QRectF(bx, by, tw, th) if tw else QRectF()
            parts = [me] + ([talk] if tw else [])
            why = []
            score = b_bias
            if wrong_menu and menu_rect is not None and any(q.intersects(menu_rect) for q in parts):
                score += 5000.0
                why.append("메뉴 가림")
            hit = max(_covered(q, all_blocks) for q in parts)
            if hit:
                score += 2000 * hit
                why.append("테두리 가림")
            hdr_hit = max(_covered(q, [hdr]) for q in parts)
            if hdr_hit > 0.01:
                score += 1800 * hdr_hit
                why.append("헤더 가림")
            giz = max(_covered(q, reserved) for q in parts) if reserved else 0.0
            if giz > 0.01:
                score += 1800 * giz
                why.append("기즈모·내비 가림")
            over = max(_covered(q, avoid) for q in parts)
            if over:
                score += 1000 * over
                why.append("대화창·카드 가림")
            out = max(1 - _covered(q, [host]) for q in parts)
            if out > 0.01:
                score += 300 * out
                why.append("3D 화면 밖")
            if any(1 - _covered(q, [bounds]) > 0.01 for q in parts):
                score += 2000
                why.append("창 밖")
            edge = min(abs(me.left() - host.left()), abs(host.right() - me.right()),
                       abs(me.top() - host.top()), abs(host.bottom() - me.bottom()))
            if edge < GAP / 2:
                score += 60
                why.append("경계에 붙음")
            score += ((me.center().x() - cx) ** 2 + (me.center().y() - cy) ** 2) ** 0.5 / 4
            if best is None or score < best["score"]:
                best = {"x": x, "y": y, "bubble_left": left, "bubble_below": below,
                        "bubble_x": bx, "bubble_y": by, "score": round(score, 1), "why": why}
    return best



class Layer(QWidget):
    """Frames and the character, over Blender's whole window, never taking clicks."""

    def __init__(self):
        super().__init__()
        _top(self, through=True)
        self.frame: screen.Frame | None = None
        self.boxes: list = []
        self.pointer: dict | None = None
        self.at: tuple[float, float] | None = None  # where the character stands now (it slides to the next frame)
        self._dodge_from: tuple[float, float] | None = None
        self._dodge_to: tuple[float, float] | None = None
        self._dodge_at: float | None = None
        self._dodge_hop: float = 0.0
        self._wrong_menu_rect: QRectF | None = None
        self._wrong_menu_name: str = ""
        self._was_wrong_menu = False
        self.walk = QTimer(interval=16, timeout=self._step)

    def set(self, frame: screen.Frame, boxes: list, pointer: dict | None, host=None, avoid=(), cursor: QPointF | None = None) -> None:
        """host: the 3D view box (Blender pixels); avoid: the overlay's own pieces (screen rects)."""
        self.frame, self.boxes, self.pointer = frame, boxes, pointer
        self.host = self._local(host) if host else QRectF(0, 0, frame.w, frame.h)
        self.avoid = [QRectF(r).translated(-frame.x, -frame.y) for r in avoid]
        is_wrong = bool(pointer and pointer.get("menu_open") and pointer.get("menu_wrong"))
        wrong_name = (pointer.get("menu_name") or "") if is_wrong else ""
        wrong_changed = is_wrong and (not self._was_wrong_menu or wrong_name != self._wrong_menu_name)
        if wrong_changed:
            bounds = QRectF(0, 0, frame.w, frame.h)
            target = self._local(pointer["box"])
            cur = cursor
            if cur is None and QApplication.instance() is not None:
                gp = QCursor.pos()
                cur = QPointF(gp.x() - frame.x, gp.y() - frame.y)
            self._wrong_menu_rect = wrong_menu_rect(target, cur, pointer.get("menu_rows", 0), bounds)
            self._wrong_menu_name = wrong_name
        elif not is_wrong:
            self._wrong_menu_rect = None
            self._wrong_menu_name = ""
        self.choice = None
        rect = (round(frame.x), round(frame.y), round(frame.w), round(frame.h))
        if self.geometry().getRect() != rect:  # only on a change (setting it every tick made the overlay jump)
            self.setGeometry(*rect)
        if pointer is None:
            self.at = None
            self._dodge_at = None
            self._dodge_hop = 0.0
        elif self.at is None:
            self.at = self._goal()  # first frame of a course: it appears there
        else:
            goal = self._goal()
            if goal != self.at:
                if wrong_changed:
                    # Short 0.2s light hop out of the unrelated menu's area
                    self._dodge_from = self.at
                    self._dodge_to = goal
                    self._dodge_at = time.monotonic()
                elif not is_wrong:
                    self._dodge_at = None
                    self._dodge_hop = 0.0
                self.walk.start()
        self._was_wrong_menu = is_wrong
        self.update()

    def _say(self) -> str:
        if not self.pointer:
            return ""
        if self.pointer.get("menu_open"):
            if self.pointer.get("menu_wrong"):
                return wrong_menu_say(self.pointer.get("menu_expected") or "")
            if self.pointer.get("menu_next_label"):
                return menu_next_say(self.pointer["menu_next_label"])
        return self.pointer.get("say") or ""

    def _bubble(self) -> tuple[float, float]:
        say = self._say()
        if not say:
            return 0.0, 0.0
        metrics = QFontMetrics(QFont(QApplication.font().family(), S.TEXT_CARD))
        return metrics.horizontalAdvance(say) + 20, S.TEXT_CARD + 14

    def _point_target(self) -> tuple[QRectF, QRectF | None, bool]:
        """(rect to point at, open menu exclusion rect or None, is_wrong_menu)."""
        target = self._local(self.pointer["box"])
        if self.pointer.get("menu_open"):
            if self.pointer.get("menu_wrong"):
                return target, self._wrong_menu_rect, True
            bounds = QRectF(0, 0, self.frame.w, self.frame.h)
            menu_rect, hi_rect = menu_rects(
                target, self.pointer.get("menu_row"), self.pointer.get("menu_rows", 0),
                bounds, depth=int(self.pointer.get("menu_depth", 0)),
            )
            return hi_rect, menu_rect, False
        return target, None, False

    def _goal(self) -> tuple[float, float]:
        """Beside the frame (or outside an open Blender menu), at the best-scoring spot (place_buddy)."""
        if self.choice is None:
            raw_target = self._local(self.pointer["box"])
            blocks = [self._local(b) for b in self.boxes if self._local(b) != raw_target]
            target, menu_rect, is_wrong = self._point_target()
            if menu_rect is None and self.pointer.get("menu"):  # closed menu button: stay clear of where it drops
                blocks.append(QRectF(raw_target.left(), raw_target.bottom(), MENU_W, MENU_H))
            self.choice = place_buddy(
                target, self.host, QRectF(0, 0, self.frame.w, self.frame.h), blocks,
                self.avoid, self._bubble(), menu_rect=menu_rect, wrong_menu=is_wrong,
            )
        return self.choice["x"], self.choice["y"]

    def _step(self) -> None:
        if self.pointer is None or self.at is None:
            self.walk.stop()
            self._dodge_at = None
            self._dodge_hop = 0.0
            return
        if self._dodge_at is not None and self._dodge_from is not None and self._dodge_to is not None:
            t = min(1.0, (time.monotonic() - self._dodge_at) / DODGE_SECONDS)
            ease = 1.0 - (1.0 - t) ** 3
            x0, y0 = self._dodge_from
            x1, y1 = self._dodge_to
            self.at = (x0 + (x1 - x0) * ease, y0 + (y1 - y0) * ease)
            self._dodge_hop = DODGE_HOP * math.sin(math.pi * t)
            if t >= 1.0:
                self.at = self._dodge_to
                self._dodge_at = None
                self._dodge_hop = 0.0
                self.walk.stop()
            self.update()
            return
        gx, gy = self._goal()
        x, y = self.at
        self._dodge_hop = 0.0
        if abs(gx - x) < 1 and abs(gy - y) < 1:
            self.at = (gx, gy)
            self.walk.stop()
        else:
            self.at = (x + (gx - x) * 0.25, y + (gy - y) * 0.25)  # ease out: about a quarter second
        self.update()

    def _local(self, box):
        left, top, w, h = self.frame.rect(box)
        return QRectF(left - self.frame.x, top - self.frame.y, w, h)

    def paintEvent(self, _):
        if self.frame is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        menu_open = bool(self.pointer and self.pointer.get("menu_open"))
        if not menu_open:  # 1: hide orange frame immediately while any popup menu is open
            p.setPen(QPen(qcolor(FRAME), 3))
            for box in self.boxes:
                p.drawRoundedRect(self._local(box).adjusted(-3, -3, 3, 3), S.RADIUS, S.RADIUS)
        if self.pointer:
            px = BUDDY_PX
            x, y = self.at
            moving = self.walk.isActive()
            if self._dodge_at is not None:
                hop_y = self._dodge_hop
            else:
                hop_y = px if moving and int(time.monotonic() * 8) % 2 else 0
            draw_buddy(p, x, y - hop_y, px)
            if not moving:  # arrived: a small orange arrow on the side that faces the frame (or highlighted menu item)
                r, _, _ = self._point_target()
                p.setPen(Qt.NoPen)
                p.setBrush(qcolor(S.BRAND))
                p.drawPolygon(_arrow(QRectF(x, y, BUDDY, BUDDY), r))
            say = self._say()
            if say:
                p.setFont(QFont(QApplication.font().family(), S.TEXT_CARD))
                tw = p.fontMetrics().horizontalAdvance(say) + 20
                th = S.TEXT_CARD + 14
                if self.choice and self.choice.get("bubble_below"):
                    bx = self.choice["bubble_x"] + (x - self.choice["x"])
                    by = y + BUDDY + GAP
                else:
                    left = bool(self.choice and self.choice["bubble_left"])
                    bx = x - GAP - tw if left else x + BUDDY + GAP
                    by = y
                bubble = QRectF(bx, by - hop_y, tw, th)
                p.setPen(QPen(qcolor(S.EDGE), 1))
                p.setBrush(qcolor(S.GLASS))
                p.drawRoundedRect(bubble, S.RADIUS, S.RADIUS)
                p.fillRect(QRectF(bx, by - hop_y, S.STRIPE, bubble.height()), qcolor(S.BRAND))
                p.setPen(qcolor(S.TEXT))
                p.drawText(bubble.adjusted(10, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, say)
        p.end()


def _arrow(me: QRectF, target: QRectF) -> list:
    """A triangle on the character's edge, pointing at the frame."""
    dx, dy = target.center().x() - me.center().x(), target.center().y() - me.center().y()
    a = 2 * BUDDY_PX
    if abs(dy) >= abs(dx):
        tx = min(max(target.center().x(), me.left() + a), me.right() - a)
        if dy < 0:
            return [QPointF(tx, me.top() - a), QPointF(tx - a, me.top()), QPointF(tx + a, me.top())]
        return [QPointF(tx, me.bottom() + a), QPointF(tx - a, me.bottom()), QPointF(tx + a, me.bottom())]
    ty = min(max(target.center().y(), me.top() + a), me.bottom() - a)
    if dx < 0:
        return [QPointF(me.left() - a, ty), QPointF(me.left(), ty - a), QPointF(me.left(), ty + a)]
    return [QPointF(me.right() + a, ty), QPointF(me.right(), ty - a), QPointF(me.right(), ty + a)]


def draw_buddy(p: QPainter, x: float, y: float, px: float, eyes: str = "open") -> None:
    """The pixel character (hud_style.BUDDY grid, 14 cells, y from the top)."""
    for cx, cy, w, h, color in S.BUDDY:
        p.fillRect(QRectF(x + cx * px, y + cy * px, w * px, h * px), qcolor(color))
    if eyes == "open":
        for ex in (5, 8):
            p.fillRect(QRectF(x + ex * px, y + 3 * px, px, px), qcolor(S.EYE))
    else:
        p.fillRect(QRectF(x + 5 * px, y + 3.5 * px, 4 * px, px / 2), qcolor(S.EYE))


# --- the folded circle ------------------------------------------------------------------------------

class Folded(QWidget):
    D = 46
    PAD = 6             # room around the circle for the 3px orange ring and appear pulse
    IDLE_MS = 100       # 10 fps: subtle bob/blink/pulse with no CPU spin
    BOB_PX = 2.0        # gentle up/down travel (points)
    BOB_PERIOD = 2.0    # seconds per bob cycle
    PULSE_COUNT = 3     # ring pulses each time the circle appears
    PULSE_PERIOD = 0.6  # seconds per ring pulse

    def __init__(self, on_open: Callable[[], None]):
        super().__init__()
        _top(self)
        self.on_open, self.unseen = on_open, False
        self.paused = False
        self._appeared_at: float | None = None
        self.anim = QTimer(self, interval=self.IDLE_MS, timeout=self.update)
        self.setFixedSize(self.D + 14 * 3 + 10, self.D + 2 * self.PAD)
        self.setToolTip(S.FOLDED)
        self.setCursor(Qt.PointingHandCursor)

    def set_paused(self, paused: bool) -> None:
        self.paused = paused
        if paused:
            self.anim.stop()
        elif self.isVisible():
            self.anim.start()
        self.update()

    def _pulse_state(self, now: float) -> tuple[float, float]:
        """(ring alpha 0-1, extra radius in px) while pulsing on appear; steady (1.0, 0.0) afterwards."""
        if self.paused or self._appeared_at is None:
            return 1.0, 0.0
        dt = now - self._appeared_at
        total = self.PULSE_COUNT * self.PULSE_PERIOD
        if dt < 0 or dt >= total:
            return 1.0, 0.0
        phase = (dt % self.PULSE_PERIOD) / self.PULSE_PERIOD
        wave = 0.5 - 0.5 * math.cos(2 * math.pi * phase)
        return 0.45 + 0.55 * wave, 2.0 * wave

    def _bob_offset(self, now: float) -> float:
        """Gentle up/down offset in px (0 when paused)."""
        if self.paused:
            return 0.0
        return -self.BOB_PX * (0.5 - 0.5 * math.cos(2 * math.pi * now / self.BOB_PERIOD))

    def showEvent(self, event):
        super().showEvent(event)
        self._appeared_at = time.monotonic()
        if not self.paused and not self.anim.isActive():
            self.anim.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.anim.stop()

    def paintEvent(self, _):
        now = time.monotonic()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        d = self.D
        x0 = self.width() - d - self.PAD
        y0 = self.PAD
        circle = QRectF(x0, y0, d, d)
        p.setPen(Qt.NoPen)
        p.setBrush(qcolor(S.GLASS))
        p.drawEllipse(circle)
        alpha, expand = self._pulse_state(now)
        ring = qcolor(S.BRAND)
        ring.setAlphaF(alpha)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(ring, S.FOLDED_RING))
        p.drawEllipse(circle.adjusted(-expand, -expand, expand, expand))
        bob = self._bob_offset(now)
        eyes = "shut" if (not self.paused and now % S.BLINK_EVERY < S.BLINK_SECONDS) else "open"
        draw_buddy(p, x0 + (d - 14 * 2) / 2, y0 + (d - 14 * 2) / 2 + 1 + bob, 2, eyes)
        if self.unseen:
            p.setPen(Qt.NoPen)
            p.setBrush(qcolor(S.BRAND))
            p.drawEllipse(QRectF(x0 + d - 12, y0, 12, 12))
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and event.position().x() > self.width() - self.D - self.PAD - 2:
            self.on_open()


# --- the dialog -------------------------------------------------------------------------------------

class DragHandle(QWidget):
    """Small top-left grip on Dialog: drag moves the dialog group, double-click resets it to bottom centre."""

    def __init__(self, on_start: Callable[[], None], on_move: Callable[[int, int], None],
                 on_end: Callable[[bool], None], on_reset: Callable[[], None]):
        super().__init__()
        self.on_start, self.on_move, self.on_end, self.on_reset = on_start, on_move, on_end, on_reset
        self._start: QPointF | None = None
        self._moved = False
        self._hover = False
        self.setFixedSize(20, 20)
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip(S.TIP_DRAG)

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _):
        p = QPainter(self)
        color = qcolor(S.PATH_NOW if (self._hover or self._start is not None) else S.QUIET)
        draw_icon(p, "grip-horizontal", QRectF(2, 2, self.width() - 4, self.height() - 4), color)
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._start = event.globalPosition()
            self._moved = False
            self.setCursor(Qt.ClosedHandCursor)
            self.on_start()
            self.update()
            event.accept()

    def mouseMoveEvent(self, event):
        if self._start is not None and event.buttons() & Qt.LeftButton:
            pos = event.globalPosition()
            dx, dy = round(pos.x() - self._start.x()), round(pos.y() - self._start.y())
            if dx or dy:
                self._moved = True
                self.on_move(dx, dy)
            event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._start is not None:
            moved = self._moved
            self._start = None
            self._moved = False
            self.setCursor(Qt.OpenHandCursor)
            self.on_end(moved)
            self.update()
            event.accept()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._start = None
            self._moved = False
            self.setCursor(Qt.OpenHandCursor)
            self.on_reset()
            self.update()
            event.accept()


def is_alpha_shortcut(key: str | None) -> bool:
    """True when the step's shortcut includes a single Latin letter key affected by Korean IME (e.g. 'S', '⌘ + R', 'Z')."""
    if not key:
        return False
    return bool(re.search(r"(?<![A-Za-z0-9])[A-Za-z](?![A-Za-z0-9])", key))


class Dialog(Box):
    def __init__(
        self,
        press: Callable[[str], None],
        on_drag_start: Callable[[], None] = lambda: None,
        on_drag_move: Callable[[int, int], None] = lambda _dx, _dy: None,
        on_drag_end: Callable[[bool], None] = lambda _moved: None,
        on_drag_reset: Callable[[], None] = lambda: None,
    ):
        super().__init__()
        _top(self)
        self.press = press
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Minimum)
        col = QVBoxLayout(self)
        col.setContentsMargins(S.PAD_X + S.STRIPE, 10, S.PAD_X, 10)
        col.setSpacing(8)
        top = QHBoxLayout()
        self.grip = DragHandle(on_drag_start, on_drag_move, on_drag_end, on_drag_reset)
        self.path = label("", "path", wrap=False)
        self.count = label("", "dim", wrap=False)
        self.chat_toggle = IconButton("message-off", S.TIP_CHAT_HIDE)
        self.menu = IconButton("menu", S.TIP_MENU)
        self.fold = IconButton("fold", S.FOLD_TIP)
        for b in (self.chat_toggle, self.menu, self.fold):
            b.setObjectName("text")
        self.chat_toggle.clicked.connect(lambda: press("chat_toggle"))
        self.menu.clicked.connect(lambda: press("menu"))
        self.fold.clicked.connect(lambda: press("fold"))
        top.addWidget(self.grip)
        top.addWidget(self.path, 1)
        top.addWidget(self.count)
        top.addWidget(self.chat_toggle)
        top.addWidget(self.menu)
        top.addWidget(self.fold)
        col.addLayout(top)
        self.body = label("", rich=True)
        self.body.setStyleSheet(f"font-size: {S.TEXT_BODY}px;")
        self.body.setAlignment(Qt.AlignLeft | Qt.AlignTop)  # a 1-line step starts where a 2-line one does
        self.mouse = Glyph("mouse")
        line = QHBoxLayout()
        line.setSpacing(6)
        line.addWidget(self.mouse, 0, Qt.AlignTop)
        line.addWidget(self.body, 1)
        col.addLayout(line)
        self.ime_hint = label(S.IME_KOREAN_HINT, "dim", wrap=True)
        self.ime_hint.setStyleSheet(f"color: {css(S.BRAND)}; font-size: {S.TEXT_SMALL}px; font-weight: 600;")
        self.ime_hint.hide()
        col.addWidget(self.ime_hint)
        self.answer = QWidget()
        acol = QVBoxLayout(self.answer)
        acol.setContentsMargins(0, 0, 0, 0)
        acol.setSpacing(4)
        self.asked = label("", "dim")
        self.reply = label("", "card")
        self.more = text_button(S.MORE)
        self.more.clicked.connect(lambda: press("more"))
        acol.addWidget(self.asked)
        acol.addWidget(self.reply)
        acol.addWidget(self.more, 0, Qt.AlignLeft)
        self.answer.hide()
        col.addWidget(self.answer)
        self.buttons_row = QHBoxLayout()
        self.buttons_row.setSpacing(8)
        self.buttons_left = QHBoxLayout()
        self.buttons_left.setSpacing(8)
        self.buttons_right = QHBoxLayout()
        self.buttons_right.setSpacing(8)
        self.manual_hint = label(S.MANUAL_NEXT_HINT, "dim", wrap=False)
        self.manual_hint.hide()
        self.done_badge = label("", "done", wrap=False)
        self.done_badge.hide()
        self.buttons_row.addLayout(self.buttons_left)
        self.buttons_row.addStretch(1)
        self.buttons_row.addWidget(self.manual_hint, 0, Qt.AlignVCenter)
        self.buttons_row.addWidget(self.done_badge, 0, Qt.AlignVCenter)
        self.buttons_row.addLayout(self.buttons_right)
        col.addLayout(self.buttons_row)
        self.bar = Bar()
        col.addWidget(self.bar)
        self._probe_w = -1  # text width the two-line reserve was measured for

    def set_chat_state(self, hidden: bool, unread: bool) -> None:
        self.chat_toggle.setToolTip(S.TIP_CHAT_SHOW if hidden else S.TIP_CHAT_HIDE)
        self.chat_toggle.active_tint = hidden
        self.chat_toggle.set_dot(hidden and unread)
        self.chat_toggle.update()

    def set_ime_hint(self, show: bool) -> None:
        if self.ime_hint.isVisibleTo(self) != bool(show):
            self.ime_hint.setVisible(bool(show))

    def fit(self, width: int) -> int:
        """Same height on every step (11-30 user: "창의 칸 크기가 움직이는 것 같다"): the text area always holds two
        lines with a keycap, so a 1-line step and a 2-line step look alike and the question box above stays put. Only
        a longer text or an answer makes it taller. Returns the height."""
        if self.width() != width or self.minimumWidth() != width:
            self.setFixedWidth(width)
        m = self.layout().contentsMargins()
        text_w = width - m.left() - m.right() - self.mouse.sizeHint().width() - 6
        if self._probe_w != text_w:
            real = self.body.text()
            cap, plain = keycap_html("가 S 가", "S"), "가 가"
            heights = []
            for two in (cap + "<br>" + plain, plain + "<br>" + cap, cap + "<br>" + cap, plain + "<br>" + plain):
                self.body.setText(two)  # measured on the real label, with its own style
                heights.append(self.body.heightForWidth(text_w))
            self.body.setText(real)
            self.body.setMinimumHeight(max(heights))
            self._probe_w = text_w
        self.layout().activate()
        height = self.layout().totalHeightForWidth(width)
        if self.height() != height or self.minimumHeight() != height:
            self.setFixedHeight(height)  # only on a change: resetting it every tick made the window jump (11-30 user)
        return height

    def set_buttons(self, items: list[QPushButton | None]) -> None:
        for box in (self.buttons_left, self.buttons_right):
            while box.count():
                item = box.takeAt(0)
                if item.widget():
                    item.widget().hide()  # deleteLater waits for the event loop; hidden now so no stale button shows
                    item.widget().deleteLater()
        target = self.buttons_left
        for w in items:
            if w is None:
                target = self.buttons_right
            else:
                target.addWidget(w)
                w.show()  # now, not on the next event loop turn, so fit() measures the row with its buttons

    def show_practice(self, pv: dict) -> None:
        self.path.setText(pv["name"])  # while asking, the body says "됐나요?" (name_shown would repeat it)
        self.count.setText("")  # the bar under the dialog already shows where you are (11-30 user: "이건 뭐고?")
        revisit = pv.get("revisit_state") or ("already" if pv.get("already_met") else "")
        show_done = bool(revisit) and not pv["asking"] and not pv["complete"]
        done_text = S.REVISIT_DONE if revisit == "done" else (S.ALREADY_MET if show_done else "")
        self.done_badge.setText(done_text)
        self.done_badge.setVisible(show_done)
        show_manual = bool(pv.get("manual")) and not pv["asking"] and not pv["complete"]
        self.manual_hint.setVisible(show_manual)
        if pv["complete"]:
            body = [S.DONE_SHORT.format(result=pv.get("result", ""))]
        elif pv["asking"]:
            body = [S.CHECK] + ([pv["check_note"]] if pv.get("check_note") else [])
        else:
            ptr = pv.get("pointer")
            hint_line = [S.POINT_HINT_3D if ptr.get("target3d") else S.POINT_HINT] if ptr else []
            body = pv["lines"] + hint_line  # hidden when no target (or 3D target is off-screen)
        self.mouse.setVisible(bool(pv.get("mouse")) and not pv["asking"] and not pv["complete"])
        self.body.setText("<br>".join(keycap_html(ln, pv.get("key")) for ln in body))
        hint, back = IconButton("bulb", S.TIP_DETAIL), IconButton("back", S.TIP_BACK)
        hint.clicked.connect(lambda: self.press("detail"))
        back.clicked.connect(lambda: self.press("back"))
        buttons = [hint, back, None]
        if pv["asking"]:
            stay = IconButton("redo", S.TIP_STAY)
            stay.clicked.connect(lambda: self.press("no"))
            last = pv["index"] + 1 >= len(pv["steps"])
            yes = IconButton("check", S.YES_LAST if last else S.YES_SHORT, primary=True)
            yes.clicked.connect(lambda: self.press("yes"))
            buttons += [stay, yes]
        elif not pv["complete"]:
            nxt = IconButton("next", S.TIP_NEXT, primary=True)
            nxt.clicked.connect(lambda: self.press("next"))
            buttons.append(nxt)
        self.set_buttons(buttons)
        self.bar.groups = pv["bar"]
        self.bar.show()
        self.bar.update()

    def show_idle(self) -> None:
        """No course running: a short greeting and the way to courses and curriculum."""
        self.path.setText(S.FOLDED)
        self.done_badge.setText("")
        self.done_badge.hide()
        self.manual_hint.hide()
        self.ime_hint.hide()
        self.count.setText("")
        self.body.setText(html.escape(S.IDLE))
        start = IconButton("play", S.COURSES, primary=True)  # buttons are icons (11-30 user)
        start.clicked.connect(lambda: self.press("menu"))
        self.set_buttons([None, start])
        self.bar.hide()

    def show_answer(self, question: str | None, text: str) -> None:
        """Answers live in the Log above the question box now; the dialog keeps only the step (11-30 user)."""
        self.answer.hide()


class AskEdit(QLineEdit):
    """Single-line question box that commits active IME composition (e.g. macOS Korean) before submitting on Enter."""

    submitted = Signal(str)

    def __init__(self):
        super().__init__()
        self._composing = False
        self._preedit = ""
        self._pending_submit = False

    def inputMethodEvent(self, event):
        preedit = event.preeditString()
        super().inputMethodEvent(event)
        self._preedit = preedit
        self._composing = bool(preedit)
        if self._pending_submit and not self._composing:
            self._pending_submit = False
            QTimer.singleShot(0, self._flush_submit)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            if self._composing:
                self._pending_submit = True
                im = QGuiApplication.inputMethod()
                if im is not None:
                    im.commit()
                QTimer.singleShot(0, self._flush_pending_fallback)
                event.accept()
                return
            event.accept()
            self._flush_submit()
            return
        super().keyPressEvent(event)

    def _flush_pending_fallback(self) -> None:
        if not self._pending_submit:
            return
        self._pending_submit = False
        cur = self.text()
        pos = max(0, min(self.cursorPosition(), len(cur)))
        text = (cur[:pos] + self._preedit + cur[pos:]).strip()
        self._composing = False
        self._preedit = ""
        if text:
            self.clear()
            self.submitted.emit(text)

    def _flush_submit(self) -> None:
        text = self.text().strip()
        if text:
            self.clear()
            self.submitted.emit(text)


class Ask(QWidget):
    """The question box above the dialog. It takes the keyboard (Korean IME works in Qt), and gives it back."""

    def __init__(self, ask: Callable[[str], None]):
        super().__init__()
        _top(self, focus=True)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.edit = AskEdit()
        self.edit.setPlaceholderText(S.ASK_HOLDER)
        self.edit.submitted.connect(self._send)
        row.addWidget(self.edit, 1)
        for text, question in S.QUICK:
            b = QPushButton(text)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(lambda _=False, q=question: ask(q))
            row.addWidget(b)
        self.ask = ask

    def fit(self, width: int) -> int:
        """Exactly the dialog's width. The quick questions go away when the window is too narrow for them, so nothing
        hangs past Blender's window (11-30 user screen). Returns the height."""
        quick = [self.layout().itemAt(i).widget() for i in range(1, self.layout().count())]
        need = 220 + sum(b.sizeHint().width() + self.layout().spacing() for b in quick)
        for b in quick:
            b.setVisible(width >= need)
        if self.width() != width or self.minimumWidth() != width:
            self.setFixedWidth(width)
        height = self.sizeHint().height()
        if self.height() != height or self.minimumHeight() != height:
            self.setFixedHeight(height)
        return height

    def _send(self, text: str) -> None:
        if text.strip():
            self.edit.clear()
            self.ask(text.strip())


# --- the conversation: translucent speech bubbles right above the question box -------------------------

REF_LINE_RE = re.compile(r"^(?:[-*•]\s*)?근거\s*[:：]\s*(.*)$")
URL_RE = re.compile(r"https?://[^\s<>&()\[\]]+[^\s<>&()\[\].,;:'\"]")
SENTENCE_SPLIT_RE = re.compile(r"(?:(?<!\d\.)(?<=\.)|(?<=[!?]))\s+")

# Well-known Blender 5.2 manual page/anchor titles in readable Korean (English) form
MANUAL_TITLES: dict[str, str] = {
    "axis_locking": "축 고정 (Axis Locking)",
    "axis-locking": "축 고정 (Axis Locking)",
    "mirror": "미러 모디파이어 (Mirror Modifier)",
    "normals": "노멀 (Normals)",
    "bevel": "베벨 (Bevel)",
    "camera_view": "카메라 보기 (Camera View)",
    "viewing-the-active-camera": "활성 카메라로 보기 (Viewing the Active Camera)",
    "align": "화면 정렬 (Align View)",
    "align-active-camera-to-view": "현재 시점에 카메라 맞추기 (Align Active Camera to View)",
    "navigation": "3D 화면 둘러보기 (Navigation)",
    "frame-selected": "선택 물체 중심으로 맞추기 (Frame Selected)",
    "scale": "크기 조절 (Scale)",
    "rotate": "회전 (Rotate)",
    "move": "이동 (Move)",
    "apply": "트랜스폼 적용 (Apply)",
    "origin": "원점 (Origin)",
    "shading": "뷰포트 셰이딩 (Viewport Shading)",
    "material-preview": "재질 미리 보기 (Material Preview)",
    "assignment": "재질 할당 (Material Assignment)",
    "material-slots": "재질 슬롯 (Material Slots)",
    "extrude": "돌출 (Extrude)",
    "inset_faces": "면 안쪽 넣기 (Inset Faces)",
    "loop_cut": "루프 컷 (Loop Cut)",
    "merge": "병합 (Merge)",
    "loops": "루프 선택 (Select Loops)",
    "subdivision_surface": "서브디비전 서피스 (Subdivision Surface)",
    "light_object": "조명 설정 (Light Settings)",
    "scene_gltf2": "glTF 2.0 내보내기 (glTF 2.0)",
    "uv": "UV 편집 (UV Editing)",
    "unwrapping": "UV 펼치기 (UV Unwrapping)",
}
_manual_index: dict[str, str] | None = None


def _load_manual_index() -> dict[str, str]:
    """Optional local Blender 5.2 manual title index from data/chunks/manual_chunks.jsonl (zero API calls)."""
    global _manual_index
    if _manual_index is not None:
        return _manual_index
    _manual_index = {}
    chunks = Path(__file__).resolve().parent.parent / "data" / "chunks" / "manual_chunks.jsonl"
    if not chunks.exists():
        return _manual_index
    try:
        with chunks.open(encoding="utf-8") as f:
            for line in f:
                row = json.loads(line)
                page = row.get("page_path", "")
                title = row.get("page_title", "")
                if page and title and page not in _manual_index:
                    _manual_index[page] = title
                anchor = row.get("anchor", "")
                heads = row.get("headings") or []
                if page and anchor:
                    _manual_index.setdefault(f"{page}#{anchor}", heads[-1] if heads else title)
    except (OSError, ValueError):
        pass
    return _manual_index


def _humanize_slug(slug: str) -> str:
    words = [w for w in re.split(r"[-_]+", slug.strip()) if w]
    if not words:
        return "Blender 설명서"
    acronyms = {"uv": "UV", "3d": "3D", "2d": "2D", "ui": "UI", "gltf": "glTF", "gltf2": "glTF 2.0", "eevee": "EEVEE"}
    return " ".join(acronyms.get(w.lower(), w.capitalize()) for w in words)


def ref_title_and_path(url: str) -> tuple[str, str]:
    """Return (readable_title, compact_path) for a Blender 5.2 manual URL."""
    base, _, anchor = url.partition("#")
    clean = base.rstrip("/")
    if MANUAL in clean:
        path = clean.split(MANUAL, 1)[1].removesuffix(".html")
    else:
        path = clean.removeprefix("https://").removeprefix("http://")
    slug = path.rsplit("/", 1)[-1] if path else ""
    if anchor and anchor.lower() in MANUAL_TITLES:
        return MANUAL_TITLES[anchor.lower()], path
    if slug.lower() in MANUAL_TITLES:
        return MANUAL_TITLES[slug.lower()], path
    idx = _load_manual_index()
    if anchor and f"{path}#{anchor}" in idx:
        return idx[f"{path}#{anchor}"], path
    if path in idx:
        return idx[path], path
    if anchor:
        return _humanize_slug(anchor), path
    if slug:
        return _humanize_slug(slug), path
    return "Blender 5.2 공식 설명서", path


def split_answer_refs(text: str) -> tuple[list[str], list[str]]:
    """Split an answer into (body_lines, ref_urls).
    Hides '근거: 없음' and removes all '근거:' lines from the body; returns unique reference URLs separately."""
    body: list[str] = []
    urls: list[str] = []
    in_refs = False
    for raw in text.strip().splitlines():
        ln = raw.strip().lstrip("#").strip().replace("**", "").replace("`", "")
        if not ln:
            continue
        m = REF_LINE_RE.match(ln)
        if m:
            in_refs = True
            for u in URL_RE.findall(m.group(1)):
                if u not in urls:
                    urls.append(u)
            continue
        if in_refs:
            found = URL_RE.findall(ln)
            if found:
                for u in found:
                    if u not in urls:
                        urls.append(u)
                continue
            if ln.strip("-*• .") in ("", "없음"):
                continue
            in_refs = False
        body.append(ln)
    return body, urls


def _split_sentences(body_lines: list[str]) -> list[str]:
    """Break answer body lines into complete sentences without cutting inside numbered prefixes like '1.'."""
    out: list[str] = []
    for ln in body_lines:
        parts = [p.strip() for p in SENTENCE_SPLIT_RE.split(ln.strip()) if p.strip()]
        out.extend(parts or ([ln.strip()] if ln.strip() else []))
    return out


def summarize_answer(body_lines: list[str], max_sentences: int = 2, max_chars: int = 140) -> tuple[list[str], bool]:
    """Collapsed bubble summary: complete sentences only (first sentence + first step if it fits).
    Never cuts mid-sentence and never appends '...' or '…'; drops overflowing sentences whole. Zero API calls."""
    sentences = _split_sentences(body_lines)
    if not sentences:
        return [], False
    shown = [sentences[0]]
    total_len = len(sentences[0])
    for s in sentences[1:max_sentences]:
        if total_len + 1 + len(s) <= max_chars:
            shown.append(s)
            total_len += 1 + len(s)
        else:
            break
    more = len(shown) < len(sentences)
    return shown, more


def short_url_label(url: str) -> str:
    """Compact readable title for a reference link inside the speech bubble."""
    title, _ = ref_title_and_path(url)
    return title


def log_lines(turns: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """[(kind, text)]: each question ("q"), then its answer's body lines ("a") with '근거:' lines removed."""
    out = []
    for question, answer in turns:
        out.append(("q", question))
        body, _ = split_answer_refs(answer)
        for ln in body:
            out.append(("a", ln))
    return out


def _links(text: str) -> str:
    """Escaped text with its manual addresses clickable (answers end with their source links)."""
    return re.sub(r"(https?://[^\s<>&()]+[^\s<>&().,])", r'<a href="\1">\1</a>', html.escape(text))


class RefChip(QPushButton):
    """Small link chip (book icon + count) on the bottom-right of the conversation strip, right above '화면이 달라요'."""

    def __init__(self):
        super().__init__("")
        self.count = 0
        self.active = False
        self.setToolTip(S.TIP_REFS)
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(22)
        self.hide()

    def set_state(self, count: int, active: bool) -> None:
        self.count, self.active = count, active
        self.setText(str(count) if count else "")
        self.setVisible(count > 0)
        border = css(S.BRAND if active else S.SECONDARY_EDGE)
        self.setStyleSheet(
            f"QPushButton {{ background: {css(S.SECONDARY)}; color: {css(S.PATH_NOW)}; "
            f"border: 1px solid {border}; border-radius: 11px; padding: 0 8px 0 22px; "
            f"min-height: 20px; font-size: {S.TEXT_SMALL}px; font-weight: 600; }}"
        )
        self.adjustSize()
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        icon_color = qcolor(S.BRAND if self.active else S.PATH_NOW)
        draw_icon(p, "book", QRectF(6, (self.height() - 12) / 2, 12, 12), icon_color)
        p.end()


class RefBubble(QWidget):
    """iMessage-style speech bubble expanding to the right of the link chip, listing readable titles that open Blender 5.2 docs."""

    TAIL = 8

    def __init__(self):
        super().__init__()
        _top(self)
        self.urls: list[str] = []
        self.tail_left = True
        col = QVBoxLayout(self)
        col.setContentsMargins(self.TAIL + 10, 8, 12, 8)
        col.setSpacing(4)
        self.body = label("", "card", rich=True)
        self.body.setTextInteractionFlags(Qt.TextBrowserInteraction)
        self.body.setOpenExternalLinks(True)
        col.addWidget(self.body)
        self.hide()

    def set_urls(self, urls: list[str], max_w: int = 320, tail_left: bool = True) -> tuple[int, int]:
        self.urls = list(urls)
        self.tail_left = tail_left
        m_left = (self.TAIL + 10) if tail_left else 10
        self.layout().setContentsMargins(m_left, 8, 12, 8)
        link_color = css(S.BRAND)
        dim_color = css(S.PATH_DIM)
        items = []
        titles = []
        for u in self.urls:
            title, path = ref_title_and_path(u)
            titles.append(title)
            sub = f'<br><span style="color:{dim_color}; font-size:10px;">{html.escape(path)}</span>' if path else ""
            items.append(
                f'<a href="{html.escape(u)}" style="color:{link_color}; text-decoration:none; font-weight:600;">'
                f'{html.escape(title)}</a>{sub}'
            )
        self.body.setText("<br>".join(items))
        metrics = QFontMetrics(QFont(QApplication.font().family(), S.TEXT_CARD))
        natural = max((metrics.horizontalAdvance(t) for t in titles), default=100) + m_left + 24
        w = max(160, min(max_w, natural))
        self.setFixedWidth(w)
        h = self.body.heightForWidth(w - m_left - 12) + 20
        self.setFixedHeight(h)
        self.update()
        return w, h

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        x0 = self.TAIL if self.tail_left else 0
        body_r = QRectF(x0 + 0.5, 0.5, self.width() - x0 - 1, self.height() - 1)
        p.setPen(QPen(qcolor(S.EDGE), 1))
        p.setBrush(qcolor(S.GLASS))
        p.drawRoundedRect(body_r, 10, 10)
        if self.tail_left:
            ty = max(14.0, self.height() - 16.0)
            tail = [QPointF(0.5, ty), QPointF(x0 + 1.5, ty - 6), QPointF(x0 + 1.5, ty + 6)]
            p.setPen(Qt.NoPen)
            p.drawPolygon(tail)
            p.setPen(QPen(qcolor(S.EDGE), 1))
            p.drawLine(tail[0], tail[1])
            p.drawLine(tail[0], tail[2])
        p.end()


class ChatBubble(QWidget):
    """Single translucent speech bubble: right-aligned grey for user questions, left-aligned black for answers."""

    RADIUS = 10
    PAD_X = 10
    PAD_Y = 4

    def __init__(self, text_html: str, mine: bool, old: bool = False):
        super().__init__()
        self.mine = mine
        self.old = old
        self.raw_html = text_html
        lay = QVBoxLayout(self)
        lay.setContentsMargins(self.PAD_X, self.PAD_Y, self.PAD_X, self.PAD_Y)
        lay.setSpacing(0)
        self.label = label(text_html, "card", wrap=True, rich=True)
        self.label.setTextInteractionFlags(Qt.TextBrowserInteraction)
        self.label.setOpenExternalLinks(True)
        fg = css(S.MUTED if old else S.TEXT)
        self.label.setStyleSheet(f"color: {fg}; font-size: {S.TEXT_CARD}px; background: transparent;")
        shadow = QGraphicsDropShadowEffect(self.label)
        shadow.setBlurRadius(3)
        shadow.setOffset(0, 1)
        shadow.setColor(qcolor(S.LOG_SHADOW))
        self.label.setGraphicsEffect(shadow)
        lay.addWidget(self.label)

    def fit_width(self, max_w: int) -> tuple[int, int]:
        """Deterministically size the bubble to hug short text and wrap long text up to max_w."""
        plain_lines = [re.sub(r"<[^>]+>", "", ln) for ln in self.raw_html.split("<br>")]
        font = QFont(QApplication.font().family())
        font.setPixelSize(S.TEXT_CARD)
        fm = QFontMetrics(font)
        natural_text_w = max((fm.horizontalAdvance(html.unescape(ln)) for ln in plain_lines), default=24) + 8
        bw = min(max_w, max(44, natural_text_w + 2 * self.PAD_X))
        text_w = max(20, bw - 2 * self.PAD_X)
        th = self.label.heightForWidth(text_w)
        if th <= 0:
            th = max(1, len(plain_lines)) * (fm.lineSpacing() + 2)
        bh = th + 2 * self.PAD_Y
        self.setFixedSize(bw, bh)
        return bw, bh

    def bg_color(self) -> tuple:
        if self.mine:
            return S.LOG_OLD_Q_BG if self.old else S.LOG_Q_BG
        return S.LOG_OLD_BG if self.old else S.LOG_BG

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(qcolor(self.bg_color()))
        p.drawRoundedRect(QRectF(self.rect()), self.RADIUS, self.RADIUS)
        p.end()


class Log(QWidget):
    """Bubble-based conversation strip right above the question box (no outer background plate).
    Collapsed: latest question (right, grey translucent) + latest answer summary (left, black translucent, complete sentences).
    Expanded ([전체 ▸]): grows upward up to half the screen height with scrolling; older turns dimmer, newest crisp."""

    SUMMARY_SENTENCES = 2

    def __init__(self, on_start_course: Callable[[dict], None] | None = None):
        super().__init__()
        _top(self)
        self.on_start_course = on_start_course
        self.turns: list[tuple[str, str]] = []
        self.recs: list[dict | None] = []
        self.bubbles: list[ChatBubble] = []
        self.start_buttons: list[QPushButton] = []
        self.open = False
        self.to_end = False  # jump to the newest bubble on the next fit: only when it opens or a message arrives
        self.waiting = False
        self.wait_started = 0.0
        self.wait_stage = "작업 상태 읽는 중…"
        self._render_key: tuple | None = None
        self._inner_h = 0
        col = QVBoxLayout(self)
        col.setContentsMargins(2, 2, 2, 2)
        col.setSpacing(4)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(False)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        self.container = QWidget()
        self.container.setObjectName("log_inner")
        self.container.setStyleSheet("#log_inner { background: transparent; }")
        self.rows = QVBoxLayout(self.container)
        self.rows.setContentsMargins(2, 2, 2, 2)
        self.rows.setSpacing(4)
        self.scroll.setWidget(self.container)
        col.addWidget(self.scroll)
        foot = QHBoxLayout()
        foot.setContentsMargins(2, 0, 2, 0)
        foot.setSpacing(6)
        self.more = text_button(S.MORE)
        self.more.clicked.connect(self.toggle)
        self.refs_btn = RefChip()
        foot.addWidget(self.more)
        foot.addStretch(1)
        foot.addWidget(self.refs_btn)
        col.addLayout(foot)

    def paintEvent(self, _):
        # 8a: no outer strip background plate; each message renders its own translucent bubble
        pass

    def _waiting_text(self) -> str:
        if "초)" in self.wait_stage:
            return self.wait_stage
        elapsed = max(0, int(time.monotonic() - self.wait_started))
        return f"{self.wait_stage} ({elapsed}초)"

    def add(self, question: str) -> None:
        self.waiting = True
        self.wait_started = time.monotonic()
        self.wait_stage = "작업 상태 읽는 중…"
        self.turns.append((question, self._waiting_text()))
        self.recs.append(None)
        self.to_end = True

    def set_stage(self, text: str) -> None:
        if self.turns and self.waiting:
            self.wait_stage = text
            self.turns[-1] = (self.turns[-1][0], self._waiting_text())

    def refresh_waiting(self) -> None:
        if self.turns and self.waiting:
            updated = self._waiting_text()
            if self.turns[-1][1] != updated:
                self.turns[-1] = (self.turns[-1][0], updated)

    def answer(self, text: str, rec: dict | None = None) -> None:
        if self.turns:
            self.waiting = False
            self.turns[-1] = (self.turns[-1][0], text)
            if rec is not None or len(self.recs) < len(self.turns):
                while len(self.recs) < len(self.turns):
                    self.recs.append(None)
                self.recs[-1] = rec
            self.to_end = True

    def toggle(self) -> None:
        self.open = not self.open
        self.to_end = True

    def visible_text(self) -> str:
        """All currently visible bubble HTML/text joined (used by tests and inspection)."""
        return "\n".join(b.label.text() for b in self.bubbles)

    def current_refs(self) -> list[str]:
        """Reference URLs for the current view (latest turn when collapsed, all turns when expanded)."""
        if not self.turns:
            return []
        source = self.turns if self.open else self.turns[-1:]
        out: list[str] = []
        for _q, a in source:
            _, urls = split_answer_refs(a)
            for u in urls:
                if u not in out:
                    out.append(u)
        return out

    def _clear_rows(self) -> None:
        self.bubbles.clear()
        self.start_buttons.clear()
        while self.rows.count():
            item = self.rows.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
            elif item.layout():
                sub = item.layout()
                while sub.count():
                    child = sub.takeAt(0)
                    if child.widget():
                        child.widget().hide()
                        child.widget().deleteLater()

    def _rebuild_bubbles(self, items: list[tuple[bool, bool, str, dict | None]], width: int) -> int:
        self._clear_rows()
        q_max = max(140, round(width * 0.72))
        a_max = max(180, round(width * 0.88))
        total_h = 4  # top + bottom margins
        row_count = 0
        for mine, old, html_text, rec in items:
            bubble = ChatBubble(html_text, mine=mine, old=old)
            _bw, bh = bubble.fit_width(q_max if mine else a_max)
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(0)
            if mine:
                row.addStretch(1)
                row.addWidget(bubble)
            else:
                row.addWidget(bubble)
                row.addStretch(1)
            self.rows.addLayout(row)
            self.bubbles.append(bubble)
            total_h += bh + (4 if row_count > 0 else 0)
            row_count += 1
            if rec and not mine:
                btn = IconButton("play", rec.get("name") or S.START_RECOMMENDED, S.START_RECOMMENDED,
                                 primary=True, fg=S.CAP_TEXT)
                btn.setStyleSheet(
                    f"QPushButton {{ background: {css(S.BRAND)}; color: {css(S.CAP_TEXT)}; "
                    f"border: 1px solid {css(S.BRAND)}; border-radius: {S.RADIUS}px; "
                    f"min-height: {S.BUTTON_H - 2}px; padding: 0 10px 0 {S.BUTTON_H - 4}px; "
                    f"font-size: {S.TEXT_SMALL + 1}px; font-weight: 700; }}"
                )
                if self.on_start_course is not None:
                    btn.clicked.connect(lambda _=False, r=rec: self.on_start_course(r))
                brow = QHBoxLayout()
                brow.setContentsMargins(0, 0, 0, 0)
                brow.setSpacing(0)
                brow.addWidget(btn)
                brow.addStretch(1)
                self.rows.addLayout(brow)
                self.start_buttons.append(btn)
                total_h += max(S.BUTTON_H, btn.sizeHint().height()) + 4
                row_count += 1
        return total_h

    def fit(self, width: int, room: float, refs_open: bool = False) -> int:
        """Lay out for this width; open, it grows up to room (points). Returns the height (0: nothing said yet)."""
        if not self.turns:
            return 0
        self.refresh_waiting()
        items: list[tuple[bool, bool, str, dict | None]] = []
        if self.open:
            last_idx = len(self.turns) - 1
            for i, (q, a) in enumerate(self.turns):
                old = i < last_idx
                rec = self.recs[i] if i < len(self.recs) else None
                items.append((True, old, html.escape(q), None))
                body, _ = split_answer_refs(a)
                a_html = "<br>".join(_links(ln) for ln in body) if body else html.escape(a)
                items.append((False, old, a_html, rec))
            has_more = True
        else:
            q, a = self.turns[-1]
            rec = self.recs[-1] if self.recs else None
            body, _ = split_answer_refs(a)
            if self.waiting:
                summary, truncated = [a], False
            else:
                summary, truncated = summarize_answer(body, self.SUMMARY_SENTENCES)
                if rec and rec.get("line") and all(rec["line"] not in s for s in summary):
                    summary = [*summary, rec["line"]]
            items.append((True, False, html.escape(q), None))
            a_html = "<br>".join(_links(ln) for ln in summary) if summary else html.escape(a)
            items.append((False, False, a_html, rec))
            has_more = len(self.turns) > 1 or truncated

        inner_w = max(120, width - 6 - (12 if self.open else 0))
        rkey = (self.open, inner_w, tuple((m, o, t, tuple(sorted(r.items())) if r else None) for m, o, t, r in items))
        if rkey != self._render_key:
            self._render_key = rkey
            self._inner_h = self._rebuild_bubbles(items, inner_w)
            self.container.setFixedSize(inner_w, self._inner_h)
            self.rows.activate()
        refs = self.current_refs()
        self.more.setText(S.LESS if self.open else S.MORE)
        show_more = self.open or has_more
        self.more.setVisible(show_more)
        self.refs_btn.set_state(len(refs), refs_open and bool(refs))
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded if self.open else Qt.ScrollBarAlwaysOff)
        if self.width() != width:
            self.setFixedWidth(width)
        foot_h = max(self.more.sizeHint().height() if show_more else 0,
                     self.refs_btn.height() if refs else 0)
        extra = 8 + (foot_h + 4 if foot_h else 0)
        height = round(min(self._inner_h + extra, max(60, room)) if self.open else self._inner_h + extra)
        self.setFixedHeight(height)
        self.layout().activate()
        if self.open and self.to_end:
            bar = self.scroll.verticalScrollBar()
            bar.setRange(0, max(0, self._inner_h - max(1, self.scroll.viewport().height())))
            bar.setValue(bar.maximum())
        self.to_end = False
        return height


# --- the card: step details, or courses and curriculum ----------------------------------------------

class Card(Box):
    def __init__(self, send: Callable[[dict], None], close: Callable[[], None]):
        super().__init__()
        _top(self, focus=True)  # the learner's name and the video address are typed here
        self.send = send
        outer = QVBoxLayout(self)
        outer.setContentsMargins(S.PAD_X + S.STRIPE, 10, 10, 10)
        head = QHBoxLayout()
        self.title = label("", "path", wrap=False)
        shut = IconButton("close", S.CLOSE)
        shut.setObjectName("text")
        shut.clicked.connect(close)
        head.addWidget(self.title, 1)
        head.addWidget(shut)
        outer.addLayout(head)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(self.scroll, 1)
        self.kind = None

    def _fresh(self) -> QVBoxLayout:
        inner = QWidget()
        inner.setObjectName("inner")
        inner.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)  # never wider than the card (11-30: cut on the right)
        col = QVBoxLayout(inner)
        col.setContentsMargins(0, 0, 6, 0)
        col.setSpacing(6)
        self.scroll.setWidget(inner)
        return col

    def _section(self, col: QVBoxLayout, title: str, icon: str, open_: bool) -> QVBoxLayout:
        head = text_button(title)
        head.setStyleSheet(f"text-align: left; padding-left: {S.BUTTON_H - 4}px; color: {css(S.PATH_DIM)}; font-weight: 600;")
        body = QWidget()
        bcol = QVBoxLayout(body)
        bcol.setContentsMargins(S.BUTTON_H - 4, 0, 0, 4)
        bcol.setSpacing(4)
        body.setVisible(open_)
        head.clicked.connect(lambda: body.setVisible(not body.isVisible()))
        holder = QWidget()
        hrow = QHBoxLayout(holder)
        hrow.setContentsMargins(0, 0, 0, 0)
        mark = QLabel()
        mark.setFixedSize(16, 16)
        mark.paintEvent = lambda _e, m=mark: _paint_icon(m, icon)
        hrow.addWidget(mark)
        hrow.addWidget(head, 1)
        col.addWidget(holder)
        col.addWidget(body)
        return bcol

    def show_detail(self, pv: dict) -> None:
        self.kind = "detail"
        self.title.setText(S.CARD_TITLE)
        col = self._fresh()
        for title, items in pv["detail"]:
            bcol = self._section(col, title, S.SECTION_ICONS.get(title, "list"), title in S.OPEN_SECTIONS)
            for item in items:
                kind = item[0]
                if kind == "text":
                    if title == "지금 할 일" and pv.get("key") and pv["key"] in item[1]:
                        bcol.addWidget(label(keycap_html(item[1], pv["key"], font_px=S.TEXT_CARD), "card", rich=True))
                    else:
                        bcol.addWidget(label(item[1], "card"))
                elif kind == "op":
                    _, state, what, key = item
                    mark = {"done": "✓", "now": "▶"}.get(state, "·")
                    use_cap = bool(key) and not (re.search("[가-힣]", key) and len(key) > 10)
                    w = label(f"{mark} {what}" + (f"  [{key}]" if key and not use_cap else ""), "done" if state == "done" else "card")
                    if state == "now":
                        w.setStyleSheet("font-weight: 600;")
                    if use_cap:
                        row = QWidget()
                        hrow = QHBoxLayout(row)
                        hrow.setContentsMargins(0, 0, 0, 0)
                        hrow.setSpacing(6)
                        hrow.addWidget(w, 1)
                        hrow.addWidget(Keycap(key, active=(state == "now"), font_px=S.TEXT_SMALL), 0, Qt.AlignVCenter)
                        bcol.addWidget(row)
                    else:
                        bcol.addWidget(w)
                elif kind == "hint":
                    bcol.addWidget(label("· " + item[1], "help"))
                elif kind == "link":
                    url, _, text = item[1].partition("|")
                    url = url if url.startswith("http") else MANUAL + url
                    b = text_button(text or url.rsplit("/", 1)[-1].replace(".html", ""))
                    b.clicked.connect(lambda _=False, u=url: QDesktopServices.openUrl(QUrl(u)))
                    bcol.addWidget(b, 0, Qt.AlignLeft)
                elif kind == "action":
                    b = QPushButton(item[1])
                    b.setFocusPolicy(Qt.NoFocus)
                    b.clicked.connect(lambda _=False, a=item[2]: self.send({"do": "press", "action": a}))
                    bcol.addWidget(b, 0, Qt.AlignLeft)
        steps = self._section(col, S.STEPS, "list", False)
        for i, step in enumerate(pv["steps"]):
            b = text_button(("✓ " if step["done"] else "") + f"{i + 1}. {step['name']}")
            b.setStyleSheet("text-align: left;" + ("font-weight: 600;" if i == pv["index"] else ""))
            b.clicked.connect(lambda _=False, n=i: self.send({"do": "goto", "index": n}))
            steps.addWidget(b)
        stop = QPushButton(S.STOP)
        stop.setFocusPolicy(Qt.NoFocus)
        stop.clicked.connect(lambda: self.send({"do": "stop"}))
        col.addWidget(stop, 0, Qt.AlignLeft)
        col.addStretch(1)

    def show_menu(self, view: dict) -> None:
        self.kind = "menu"
        self.title.setText(S.TIP_MENU)
        col = self._fresh()
        cur = view.get("curriculum") or {}
        if cur:
            self._curriculum(col, cur)
        # 따라 하기와 커리큘럼을 하나로(11-30 사용자 "왜 따로냐"): 들어 있는 과정은 모두 커리큘럼 단원이 부르니, 따로 둘 것은
        # 영상으로 만든 내 과정뿐이다. 커리큘럼이 없을 때만 예전처럼 과정 목록 전체를 보인다.
        courses = view.get("courses", [])
        if not cur:  # no curriculum: the plain course list, open
            plain = self._section(col, S.COURSES, "play", True)
            for c in courses:
                if c["level"] != "영상":
                    b = IconButton("play", c["summary"], c["name"])
                    b.clicked.connect(lambda _=False, cid=c["id"]: self.send({"do": "start", "course": cid}))
                    plain.addWidget(b)
        video = self._section(col, f"{S.EXPERIMENT} · {S.VIDEO_MAKE}", "play", False)  # 완성도가 애매해 실험 기능으로(11-30 사용자)
        video.addWidget(label(S.EXPERIMENT_NOTE, "help"))
        for c in courses:
            if c["level"] == "영상":  # courses made from a video
                b = IconButton("play", c["summary"], c["name"])
                b.clicked.connect(lambda _=False, cid=c["id"]: self.send({"do": "start", "course": cid}))
                video.addWidget(b)
        video.addWidget(label(S.VIDEO_HOWTO_SHORT, "help"))
        url = QLineEdit()  # the learner brings the video; no list is built into the app (11-30 user)
        url.setPlaceholderText(S.VIDEO_URL_HOLDER)
        script = QPlainTextEdit()  # the transcript is pasted here (11-30 user: the help said "copy" with no place to put it)
        script.setPlaceholderText(S.VIDEO_SCRIPT_HOLDER)
        script.setFixedHeight(70)
        make = QPushButton(S.VIDEO_MAKE)
        make.clicked.connect(lambda: self.send({"do": "video_course", "url": url.text().strip(), "title": "",
                                                "transcript": script.toPlainText().strip()}))
        for w in (url, script, make):
            video.addWidget(w)
        col.addStretch(1)

    def _curriculum(self, col: QVBoxLayout, cur: dict) -> None:
        sec = self._section(col, S.CURRICULUM, "goal", True)
        goal = QComboBox()
        goal.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        goal.setMinimumContentsLength(8)
        for g in cur["goals"]:
            goal.addItem(g["name"], g["id"])
        goal.setCurrentIndex(max(0, [g["id"] for g in cur["goals"]].index(cur["goal"]) if cur["goal"] in
                                 [g["id"] for g in cur["goals"]] else 0))
        goal.activated.connect(lambda i: self.send({"do": "goal", "goal": goal.itemData(i)}))
        sec.addWidget(goal)
        if cur.get("locked"):  # 처음엔 기초만: 다 끝내거나 건너뛰면 심화 갈래가 열린다(11-30 사용자 나무 구조)
            skip = QPushButton(S.SKIP_BASICS)
            skip.clicked.connect(lambda: self.send({"do": "unlock"}))
            sec.addWidget(label(S.SKIP_BASICS_ASK, "help"))
            sec.addWidget(skip, 0, Qt.AlignLeft)
        done, total = cur["path"]
        bar = Bar()
        bar.groups = [[("done", 1.0)] * done + [("next", 0.0)] * (total - done)] if total else []
        sec.addWidget(bar)
        sec.addWidget(label(f"{done}/{total}", "dim"))
        if cur.get("just_done"):
            sec.addWidget(label("✓ " + cur["just_done"], "done"))
        nxt = cur.get("next")
        if nxt:
            sec.addWidget(label(f"{nxt['id']} {nxt['name']}", "path"))
            sec.addWidget(label(nxt["goal"], "help"))
            row = QHBoxLayout()
            if nxt["action"] == "course":
                btn_text = S.REPLAY if nxt.get("done") else S.COURSES
                go = IconButton("play", nxt.get("course_name") or btn_text, btn_text, primary=True)
                go.clicked.connect(lambda: self.send({"do": "start", "course": nxt["value"], "step": nxt.get("step", "")}))
                row.addWidget(go)
            elif nxt["action"] == "video":
                go = IconButton("play", "영상", "영상 보기", primary=True)
                go.clicked.connect(lambda: self.send({"do": "video_open", "n": nxt["value"]}))
                row.addWidget(go)
            if nxt.get("review"):
                rv = IconButton("search", "내 작품이 목표에 맞는지 검사", "작품 검사")
                rv.clicked.connect(lambda: self.send({"do": "review", "unit": nxt["id"]}))
                row.addWidget(rv)
            if not nxt.get("done"):
                ok = IconButton("check", "점검 문장을 다 할 수 있으면 이 단원을 끝낸 것으로 · " + " / ".join(nxt.get("check", [])), "했어요")
                ok.clicked.connect(lambda: self.send({"do": "unit_done", "unit": nxt["id"]}))
                row.addWidget(ok)
            row.addStretch(1)
            sec.addLayout(row)
        rv = cur.get("review")
        if rv and rv.get("unit") != (nxt or {}).get("id"):  # an older unit's result (11-30 user: P03 showed D2a's)
            if rv.get("passed"):  # passing moves `next` on, so say it passed in one line instead of dropping it
                sec.addWidget(label(S.REVIEW_PASSED.format(unit=f"{rv.get('unit', '')} {rv.get('name', '')}".strip()), "done"))
            rv = None
        if rv:  # the last 작품 검사 (11-30 user: "그 밑에 체크리스트는 또 뭐지")
            sec.addWidget(label(S.REVIEW_HEAD.format(unit=f"{rv.get('unit', '')} {rv.get('name', '')}".strip()), "dim"))
            for r in rv["results"]:
                sec.addWidget(label(("✓ " if r["ok"] else "✗ ") + r["text"] + ("" if r["ok"] or not r.get("detail") else f" · {r['detail']}"),
                                    "done" if r["ok"] else "help"))
        row = QHBoxLayout()
        name = QLineEdit(cur.get("learner", ""))
        name.setPlaceholderText("내 이름")
        name.hide()  # 발표 동안 숨김(11-30 사용자). 반 보고서용으로 발표 뒤 다시 켤 수 있게 코드는 둔다
        name.editingFinished.connect(lambda: self.send({"do": "learner", "name": name.text().strip()}))
        out = IconButton("export", "진도 파일 저장")
        out.clicked.connect(lambda: self.send({"do": "export"}))
        out.hide()  # 강사 보고서용이라 발표 동안 숨김(11-30 사용자 "다 뭐야"), 이름 칸과 함께 발표 뒤 다시 켠다
        row.addWidget(name, 1)
        row.addWidget(out)
        sec.addLayout(row)
        whole = self._section(col, "전체 지도", "list", False)
        track = None
        units = cur.get("map", [])
        branch = cur.get("goal", "basic") != "basic"
        if branch:  # 갈래를 고르면 그 갈래만, 단원마다 목표·점검 문장까지(11-30 사용자 "VFX 선택 상태에서는 기초가 보일 필요가 없다")
            units = [u for u in units if not u.get("base")]
        for u in units:
            if u["track"] != track:
                track = u["track"]
                whole.addWidget(label(track, "head"))
            row = QPushButton(f"{u['mark']} {u['id']} {u['name']}")  # 누르면 그 단원으로 건너뛴다(11-30 사용자)
            row.setObjectName("unit_done" if u["mark"] == "✓" else "unit")
            row.setCursor(Qt.PointingHandCursor)
            row.clicked.connect(lambda _=False, uid=u["id"]: self.send({"do": "pick", "unit": uid}))
            whole.addWidget(row)
            if branch:
                for line in [u.get("goal")] + ["· " + c for c in u.get("check", [])]:
                    if line:
                        whole.addWidget(label(line, "help"))


def _paint_icon(widget: QWidget, kind: str) -> None:
    p = QPainter(widget)
    draw_icon(p, kind, QRectF(widget.rect()), qcolor(S.PATH_DIM))
    p.end()


# --- the controller ---------------------------------------------------------------------------------

class Overlay:
    """Takes views from the add-on, places the surfaces over Blender, sends presses back."""

    def __init__(
        self,
        mailbox,
        ask: Callable[[str], None],
        open_chat: Callable[[], None],
        state_path: Path | None = None,
        ime_check: Callable[[], bool] | None = None,
    ):
        self.mailbox, self.ask_engine, self.open_chat = mailbox, ask, open_chat
        self.state_path = state_path if state_path is not None else data_dir() / OVERLAY_STATE
        self._ime_check = ime_check if ime_check is not None else macapi.is_korean_input_source
        self.dialog_offset: tuple[float, float] | None = load_offset(self.state_path)
        self.chat_hidden: bool = load_chat_hidden(self.state_path)
        self.chat_unread: bool = False
        self.dragging = False
        self._drag_origin: tuple[int, int] | None = None
        self._last_frame: screen.Frame | None = None
        self.view: dict | None = None
        self.view_at = -1e9
        self.folded = True  # no course yet: the circle; a course starting opens the dialog
        self.had_course = False
        self.card_kind: str | None = None
        self.question: str | None = None
        self.answer = ""
        self.shown_key = None
        self.layer = Layer()
        self.dialog = Dialog(self.press, self._drag_start, self._drag_move, self._drag_end, self._drag_reset)
        self.dialog.set_chat_state(self.chat_hidden, self.chat_unread)
        self.ask_box = Ask(self.ask)
        self.log = Log(self._start_recommended)
        self.log.more.clicked.connect(self.place)
        self.ref_bubble = RefBubble()
        self.refs_open = False
        self.log.refs_btn.clicked.connect(self._toggle_refs)
        self._dimmed: set[QWidget] = set()
        self.circle = Folded(lambda: self.press("unfold"))
        self.card = Card(self.send, lambda: self.press("card_close"))
        self.timer = QTimer(interval=PLACE_EVERY, timeout=self.place)
        self.timer.start()
        self.moved: tuple | None = None  # (place, front window, surfaces shown) of the last stacking (window_rules.needs_move)
        self.asking_until = 0.0  # focus_ask: until then the helper may stay the front app
        self.quiet: set[int] = set()  # Mac window numbers already made non-activating
        self.activation = macapi.watch_activation(self._front_changed)  # Mac: the front app changed, follow now (old app)

    @property
    def active(self) -> bool:
        return self.view is not None and time.monotonic() - self.view_at < STALE

    # -- from the add-on
    def take_view(self, view: dict) -> None:
        self.view, self.view_at = view, time.monotonic()
        pv = view.get("practice")
        if bool(pv) != self.had_course:
            self.had_course = bool(pv)
            self.folded = not pv
        # the curriculum too: a press on a map unit changes only it, and the card kept the old ▶ (11-30 Mac: "눌러도 반응이 없네")
        ptr = pv.get("pointer") if pv else None
        key = repr((pv and {k: v for k, v in pv.items() if k != "pointer"}, bool(ptr), bool(ptr and ptr.get("target3d")),
                    view.get("curriculum"), self.folded))  # the hint line follows whether a frame/3D target was found
        if key != self.shown_key:
            self.shown_key = key
            if pv:
                self.dialog.show_practice(pv)
                if pv.get("unseen") is not None:
                    self.circle.unseen = bool(pv["unseen"]) and self.folded
            else:
                self.dialog.show_idle()
            self.dialog.show_answer(None, "")
            if self.card_kind == "detail" and pv:
                self.card.show_detail(pv)
            elif self.card_kind == "menu":
                self.card.show_menu(view)
        self.place()

    # -- presses
    def send(self, command: dict) -> None:
        self.mailbox.send(command)
        self.give_back()

    def _front_changed(self, pid: int) -> None:
        """Mac: the helper became the front app without the learner reaching for the question box (a press on a
        button, a redraw): hand Blender the keyboard again at once. Mac check 11-30: from the 2nd press on, Tab stayed
        with the helper."""
        if pid == os.getpid() and not self._typing():
            self.give_back()
        self.place()

    def _typing(self) -> bool:
        """The learner is in (or reaching for) the question box, or a list popup is open."""
        if self.dragging:
            return False
        over_ask = self.ask_box.isVisible() and self.ask_box.frameGeometry().contains(QCursor.pos())
        reaching = time.monotonic() < self.asking_until  # F10 just activated the helper for the question box
        return reaching or over_ask or self.ask_box.edit.hasFocus() or QApplication.activePopupWidget() is not None

    def _drag_start(self) -> None:
        self.dragging = True
        self._drag_origin = (self.dialog.x(), self.dialog.y())
        self.give_back()

    def _drag_move(self, dx: int, dy: int) -> None:
        if self._drag_origin is None or self.view is None or self._last_frame is None or not self.view.get("host"):
            return
        ox, oy = self._drag_origin
        frame = self._last_frame
        host = frame.rect(self.view["host"])
        size = (self.dialog.width(), self.dialog.height())
        bounds = (frame.x, frame.y, frame.w, frame.h)
        above = self.ask_box.height() + 6
        cand = dialog_ratio(host, (ox + dx, oy + dy), size)
        cx, cy = dialog_spot(host, cand, size, bounds, above=above)
        self.dialog_offset = dialog_ratio(host, (cx, cy), size)
        self._lay_out(self.view, frame)
        self.give_back()

    def _drag_end(self, moved: bool) -> None:
        self.dragging = False
        self._drag_origin = None
        if moved:
            save_offset(self.state_path, self.dialog_offset)
        self.give_back()

    def _drag_reset(self) -> None:
        self.dragging = False
        self._drag_origin = None
        self.dialog_offset = None
        save_offset(self.state_path, None)
        self.place()
        self.give_back()

    def give_back(self) -> None:
        """The keyboard back to Blender, unless the learner is typing in the question box or the card."""
        if self.view and not (self.ask_box.edit.hasFocus() or QApplication.focusWidget() in (self.ask_box.edit,)):
            pid = self.view["window"]["pid"]
            QTimer.singleShot(0, lambda: screen.activate(pid))

    def _toggle_refs(self) -> None:
        self.refs_open = not self.refs_open
        self.give_back()
        self.place()

    def press(self, action: str) -> None:
        if action == "fold":
            self.folded, self.card_kind, self.refs_open = True, None, False
            self.send({"do": "press", "action": "fold"})
        elif action == "unfold":
            self.folded = False
            self.circle.unseen = False
            self.send({"do": "press", "action": "unfold"})
        elif action in ("detail", "menu"):
            self.card_kind = None if self.card_kind == action else action
            self.shown_key = None
            if self.view:
                self.take_view(self.view)
            self.give_back()
        elif action == "card_close":
            self.card_kind = None
            self.place()
            self.give_back()
        elif action == "more":  # the conversation strip opens upward in place, or closes (11-30 user: no other window)
            self.log.toggle()
            self.give_back()
        elif action == "chat_toggle":  # 9: hide/show conversation bubbles (keep question box), persisted in overlay.json
            self.chat_hidden = not self.chat_hidden
            if self.chat_hidden:
                self.refs_open = False
            else:
                self.chat_unread = False
            save_chat_hidden(self.state_path, self.chat_hidden)
            self.dialog.set_chat_state(self.chat_hidden, self.chat_unread)
            self.give_back()
        else:
            self.send({"do": "press", "action": action})
        self.place()

    def ask(self, question: str) -> None:
        self.question, self.answer = question, ""
        self.log.add(question)
        self.mailbox.send({"do": "state"})  # the add-on posts a fresh work state; the window asks once it is in
        self.ask_engine(question)
        self.give_back()
        self.place()

    def show_stage(self, text: str) -> None:
        """Show engine progress stage + elapsed seconds in the answer bubble while waiting."""
        if self.question is not None and self.log.waiting:
            self.log.set_stage(text)
            self.place()

    def focus_ask(self) -> None:
        """F10 while the overlay is up: the keyboard goes to the question box (typed Korean works there)."""
        if self.folded:
            self.press("unfold")
        self.place()
        self.ask_box.show()
        self.ask_box.raise_()
        self.asking_until = time.monotonic() + 1.5
        self.ask_box.activateWindow()
        self.ask_box.edit.setFocus()

    def _start_recommended(self, rec: dict) -> None:
        """Start the recommended curriculum course or open the recommended branch unit."""
        if rec.get("action") == "start" and rec.get("course"):
            self.send({"do": "start", "course": rec["course"], "step": rec.get("step", "")})
        elif rec.get("action") == "branch":
            if rec.get("goal"):
                self.send({"do": "goal", "goal": rec["goal"]})
            if rec.get("unit"):
                self.send({"do": "pick", "unit": rec["unit"]})
            self.card_kind = "menu"
            self.shown_key = None
            if self.view:
                self.take_view(self.view)
        self.place()

    def show_answer(self, text: str, final: bool = False) -> None:
        if self.question is not None:
            rec = None
            if final:
                cur = self.view.get("curriculum") if self.view else None
                courses = self.view.get("courses") if self.view else None
                rec = recommend_course(self.question, cur, courses)
                if rec:
                    text = append_recommendation(text, rec)
            self.answer = text
            self.log.answer(text, rec=rec)
            if self.chat_hidden:
                self.chat_unread = True
                self.dialog.set_chat_state(self.chat_hidden, self.chat_unread)
            self.place()

    # -- placing
    def hide_all(self) -> None:
        self._dimmed.clear()
        for w in (self.layer, self.dialog, self.ask_box, self.log, self.ref_bubble, self.circle, self.card):
            w.setWindowOpacity(1.0)
            w.hide()

    @staticmethod
    def _front() -> tuple[int, int | None, bool]:
        """(front window, front pid or None when unknown, the Dock/taskbar is in front)."""
        mac = macapi.foreground()
        return mac if mac is not None else (0, screen.front_pid(), False)

    def place(self) -> None:
        """Follow Blender: where (window_rules), then lay out the surfaces, then stack them (Mac)."""
        if not self.active:
            return self.hide_all()
        view = self.view
        screen_obj = QGuiApplication.primaryScreen()
        frame = screen.blender_frame(view["window"], screen_obj.devicePixelRatio() if screen_obj else 1.0,
                                     screens=tuple(s.devicePixelRatio() for s in QGuiApplication.screens()))
        front_window, front_pid, taskbar = self._front()
        pid = view["window"]["pid"]
        where = where_to(Screen(front_pid, taskbar, pid, frame is not None and bool(view.get("host"))), os.getpid())
        if where == Place.HIDDEN or (where == Place.BEHIND and not macapi.READY):  # Qt alone cannot sit between two apps
            self.moved = None
            return self.hide_all()
        if where == Place.KEEP and not self.layer.isVisible():
            return
        self._lay_out(view, frame)
        if macapi.READY and where != Place.KEEP:
            self._stack(where, front_window, pid)

    def _stack(self, where: Place, front_window: int, pid: int) -> None:
        shown = tuple(w for w in (self.layer, self.card, self.log, self.ref_bubble, self.ask_box, self.dialog, self.circle)
                      if w.isVisible())
        numbers = [macapi.native_window(int(w.winId())) for w in shown]
        for w, n in zip(shown, numbers, strict=True):  # clicks on these leave Blender in front (the question box still takes typing)
            if n:
                macapi.stay_with_blender(n)
            if w is not self.ask_box and n:
                macapi.no_activate(n)  # every time: Qt resets the style mask when it redraws a window (Mac check 11-30)
            if w is not self.layer and n:
                macapi.set_click_through(n, w in self._dimmed)
        fresh = [n for n in numbers if n and n not in self.quiet]
        self.quiet.update(fresh)
        if fresh:
            self.give_back()  # the first show made the helper the front app (Mac check 11-30)
        last = self.moved[:2] if self.moved and self.moved[2] == shown else None
        lost = where == Place.TOP and any(macapi.lost_top(n) for n in numbers)
        if not needs_move(where, front_window, last) and not lost:
            return
        blender = screen.blender_window_number(pid) if where == Place.BEHIND else 0
        for n in numbers:
            macapi.put_on_top(n) if where == Place.TOP else macapi.put_behind(n, blender)
        self.moved = (where, front_window, shown)

    def _lay_out(self, view: dict, frame) -> None:
        self._last_frame = frame
        host = frame.rect(view["host"])
        left, top, w, h = host
        pointer = (view.get("practice") or {}).get("pointer") if not self.folded else None
        if self.folded:
            self._dimmed.clear()
            self.layer.set(frame, view.get("highlights", []), pointer, view["host"])
            self.layer.show()
            for x in (self.dialog, self.ask_box, self.log, self.ref_bubble, self.card):
                x.setWindowOpacity(1.0)
                x.hide()
            self.circle.move(round(left + w - self.circle.width() - MARGIN), round(top + h - self.circle.height() - MARGIN))
            self.circle.show()
            self.circle.update()
            return
        self.circle.hide()
        pv = view.get("practice")
        show_ime = (
            bool(pv) and not pv.get("asking") and not pv.get("complete")
            and is_alpha_shortcut(pv.get("key"))
            and not self.ask_box.edit.hasFocus()
            and bool(self._ime_check())
        )
        self.dialog.set_ime_hint(show_ime)
        self.dialog.set_chat_state(self.chat_hidden, self.chat_unread)
        width = round(min(DIALOG_MAX_W, w - 2 * MARGIN - Folded.D - MARGIN))
        height = self.dialog.fit(width)
        ask_h = self.ask_box.fit(width)
        bounds = (frame.x, frame.y, frame.w, frame.h)
        dx, dy = dialog_spot(host, self.dialog_offset, (width, height), bounds, above=ask_h + 6)
        self.dialog.move(dx, dy)
        ask_y = dy - ask_h - 6
        self.ask_box.move(dx, ask_y)
        self.dialog.show()
        self.ask_box.show()
        top_edge = ask_y
        bottom_edge = dy + height
        room_above = top_edge - 6 - (frame.y + MARGIN)
        room_below = (frame.y + frame.h - MARGIN) - (bottom_edge + 6)
        log_below = room_above < 60 and room_below > room_above
        half_screen = frame.h * 0.5  # 8d: expanded conversation max height is half of the screen
        log_room = min(room_below if log_below else room_above, half_screen) - (60 if self.card_kind else 0)
        log_h = 0 if self.chat_hidden else self.log.fit(width, log_room, refs_open=self.refs_open)
        if log_h:
            if log_below:
                log_y = bottom_edge + 6
                if log_y + log_h > frame.y + frame.h - MARGIN:
                    log_h = max(30, round(frame.y + frame.h - MARGIN - log_y))
                    self.log.setFixedHeight(log_h)
                self.log.move(dx, log_y)
                bottom_edge = log_y + log_h
            else:
                if top_edge - 6 - log_h < frame.y + MARGIN:
                    log_h = max(30, round(top_edge - 6 - (frame.y + MARGIN)))
                    self.log.setFixedHeight(log_h)
                top_edge = top_edge - 6 - log_h
                self.log.move(dx, top_edge)
            self.log.show()
        else:
            self.log.hide()
        refs = self.log.current_refs() if (log_h and not self.chat_hidden) else []
        if self.refs_open and refs and not self.chat_hidden:
            room_right = (frame.x + frame.w - MARGIN) - (dx + width + 6)
            if room_right >= 160:
                bw, bh = self.ref_bubble.set_urls(refs, max_w=min(320, round(room_right)), tail_left=True)
                bx = dx + width + 6
                by = min(round(frame.y + frame.h - MARGIN - bh),
                         max(round(frame.y + MARGIN), self.log.y() + self.log.height() - bh))
            else:
                bw, bh = self.ref_bubble.set_urls(refs, max_w=min(320, width), tail_left=False)
                bx = max(round(frame.x + MARGIN), dx + width - bw)
                by = max(round(frame.y + MARGIN), self.log.y() - bh - 6)
            self.ref_bubble.move(bx, by)
            self.ref_bubble.show()
        else:
            if not refs or self.chat_hidden:
                self.refs_open = False
            self.ref_bubble.hide()
        if self.card_kind:  # above the question box (or below dialog if dragged to the top), never past Blender's window
            room_above = top_edge - 6 - (frame.y + MARGIN)
            room_below = (frame.y + frame.h - MARGIN) - (bottom_edge + 6)
            card_below = room_above < 100 and room_below > room_above
            room = room_below if card_below else room_above
            card_h = round(max(60, min(h * 0.6, 520, room)))  # never onto the question box
            card_w = min(420, width)
            if self.card.size().toTuple() != (card_w, card_h):
                self.card.setFixedSize(card_w, card_h)
            if card_below:
                card_y = min(round(frame.y + frame.h - MARGIN - card_h), bottom_edge + 6)
            else:
                card_y = max(round(frame.y + MARGIN), top_edge - 6 - card_h)
            self.card.move(dx, card_y)
            self.card.show()
        else:
            self.card.hide()
        # Dim (and pass clicks through on Mac) any surface covering an open Blender menu's blue highlight (or wrong menu)
        surf_map = {"dialog": self.dialog, "ask_box": self.ask_box, "log": self.log,
                    "ref_bubble": self.ref_bubble, "card": self.card}
        pieces = [w.frameGeometry() for w in (self.dialog, self.ask_box, self.log, self.ref_bubble, self.card) if w.isVisible()]
        boxes = [] if (pointer and pointer.get("menu_open")) else view.get("highlights", [])
        self.layer.set(frame, boxes, pointer, view["host"], pieces)
        self.layer.show()
        dim_names: set[str] = set()
        if pointer and pointer.get("menu_open"):
            visible_rects = {name: QRectF(widget.geometry()) for name, widget in surf_map.items() if widget.isVisible()}
            if pointer.get("menu_wrong") and self.layer._wrong_menu_rect is not None:
                wrong_r = QRectF(self.layer._wrong_menu_rect).translated(frame.x, frame.y)
                dim_names = occluded_surfaces(wrong_r, wrong_r, visible_rects, exact_row=False)
            else:
                pt_rect = QRectF(*frame.rect(pointer["box"]))
                menu_r, hi_r = menu_rects(
                    pt_rect, pointer.get("menu_row"), pointer.get("menu_rows", 0),
                    QRectF(frame.x, frame.y, frame.w, frame.h), depth=int(pointer.get("menu_depth", 0)),
                )
                dim_names = occluded_surfaces(hi_r, menu_r, visible_rects, exact_row=pointer.get("menu_row") is not None)
        self._dimmed = {surf_map[name] for name in dim_names}
        for name, widget in surf_map.items():
            want_op = S.MENU_DIM_OPACITY if name in dim_names else 1.0
            if abs(widget.windowOpacity() - want_op) > 0.01:  # Qt quantizes windowOpacity to 1/255
                widget.setWindowOpacity(want_op)
