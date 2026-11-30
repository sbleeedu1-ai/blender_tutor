"""Helper chat window: speech bubbles, streaming answers, feedback buttons, Esc to a corner icon.
Under an answer, one button per screen place it names (app/targets.py): pressing it has Blender frame that place."""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QKeySequence, QPainter, QPalette, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.chat import Conversation, append_log, linkify, log_record, stage
from app.hud import S, css, qcolor
from app.receiver import Pointer
from app.targets import targets

STATE_WAIT = 1.5  # seconds the overlay's question waits for a fresh work state
FEEDBACK = False  # 해결됐어요/안 됐어요: 서비스로 낼 때 동의를 받고 켠다(11-30 사용자 "지금 당장은 굳이", decisions D074)
POINT_WAIT = 5.0  # seconds to wait for the add-on to say whether it found the place


class Turn:
    """One question and its answer (what the feedback log line is made of)."""

    def __init__(self, question: str, state: dict | None, history: list[dict]):
        self.question, self.state, self.history = question, state, history
        self.answer, self.marks, self.dollars = "", {}, 0.0
        self.bubble: Bubble | None = None
        self.buttons: list[QPushButton] = []
        self.point_row: QHBoxLayout | None = None
        self.seen = None  # engine.latest when asked: the previous answer's trace
        self.from_overlay = False  # asked from the question box over Blender
        self.started_at = time.monotonic()


class Bridge(QObject):
    """Signals from the receiver/worker threads to the window (Qt queues them onto the GUI thread)."""

    state_received = Signal(object)
    stage_changed = Signal(object, str)
    piece = Signal(object, str)
    finished = Signal(object)
    failed = Signal(object, str)
    pointed = Signal(int, bool)  # the add-on's answer to a screen target: seq, found
    view_received = Signal(object)  # the add-on's screen view (app/overlay.py draws it over Blender)


class Bubble(QFrame):
    def __init__(self, text: str, mine: bool):
        super().__init__()
        self.setObjectName("mine" if mine else "helper")
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.label.setTextFormat(Qt.PlainText if mine else Qt.MarkdownText)
        self.label.setOpenExternalLinks(True)
        self.label.setTextInteractionFlags(Qt.TextBrowserInteraction)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.addWidget(self.label)
        self.set_text(text)

    def set_text(self, text: str) -> None:
        self.label.setText(text if self.label.textFormat() == Qt.PlainText else linkify(text))


class ChatInput(QPlainTextEdit):
    """Enter sends, Shift+Enter adds a line. IME composition (Korean) arrives as inputMethodEvent, not here."""

    submitted = Signal(str)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not event.modifiers() & Qt.ShiftModifier:
            text = self.toPlainText().strip()
            if text:
                self.submitted.emit(text)
            return
        super().keyPressEvent(event)


class CornerIcon(QWidget):
    """Small always-on-top circle in the screen corner; click brings the chat window back."""

    clicked = Signal()

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_MacAlwaysShowToolWindow)  # Mac hides tool windows when the app is inactive
        self.setFixedSize(48, 48)
        self.setToolTip("Blender 첫걸음 도우미 (F10)")
        area = QApplication.primaryScreen().availableGeometry()
        self.move(area.right() - 48 - 16, area.bottom() - 48 - 16)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(qcolor(S.BASE_SOLID))
        p.setPen(qcolor(S.BRAND))
        p.drawEllipse(self.rect().adjusted(2, 2, -2, -2))
        p.setPen(qcolor(S.BRAND))
        p.setFont(QFont(p.font().family(), 18, QFont.Bold))
        p.drawText(self.rect(), Qt.AlignCenter, "?")

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        menu.addAction("도우미 끝내기", QApplication.quit)
        menu.exec(event.globalPos())


class Window(QWidget):
    def __init__(self, engine_factory: Callable[[], object], log_path: Path, pointer: Pointer | None = None):
        super().__init__(None, Qt.Window | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("Blender 첫걸음 도우미")
        self.setObjectName("chat")
        self.setStyleSheet(f"QWidget#chat {{ background: {css(S.BASE_SOLID)}; }} QFrame#helper {{ background: {css(S.SECONDARY)};"
                           f" border-radius: {S.RADIUS}px; }} QFrame#mine {{ border-color: {css(S.BRAND)}; }}")
        palette = QApplication.palette()  # Markdown links take the app palette's link colour
        palette.setColor(QPalette.Link, qcolor(S.BRAND))
        QApplication.setPalette(palette)
        self.resize(420, 640)
        area = QApplication.primaryScreen().availableGeometry()
        self.move(area.right() - 420 - 24, area.top() + 60)

        self.engine_factory, self.log_path = engine_factory, log_path
        self.pointer = pointer or Pointer()
        self.pointing: dict[int, tuple[QPushButton, str]] = {}  # seq -> (button, label) waiting for Blender
        self.engine = None
        self.conversation = Conversation()
        self.pending: Turn | None = None
        self.pool = ThreadPoolExecutor(1)  # one worker: engine start-up first, then questions in order
        self.pool.submit(self._get_engine)

        self.bridge = Bridge()
        self.bridge.state_received.connect(self.take_state)
        self.bridge.piece.connect(self._show_piece)
        self.bridge.finished.connect(self._finish)
        self.bridge.failed.connect(self._fail)
        self.bridge.pointed.connect(self._pointed)

        inner = QWidget()
        inner.setObjectName("chat")
        self.rows = QVBoxLayout(inner)
        self.rows.setContentsMargins(10, 10, 10, 10)
        self.rows.setSpacing(8)
        self.rows.addStretch()
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setWidget(inner)
        bar = self.scroll.verticalScrollBar()
        bar.rangeChanged.connect(lambda _lo, hi: bar.setValue(hi))

        self.input = ChatInput()
        self.input.setPlaceholderText("무엇이 막혔나요? (Enter 보내기, Shift+Enter 줄 바꿈)")
        self.input.setFixedHeight(72)
        self.input.submitted.connect(self.ask)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 10)
        layout.addWidget(self.scroll, 1)
        bottom = QHBoxLayout()
        bottom.setContentsMargins(10, 0, 10, 0)
        bottom.addWidget(self.input)
        layout.addLayout(bottom)

        self.icon = CornerIcon()
        self.icon.clicked.connect(self.summon)
        for key in ("Esc", "F10"):
            QShortcut(QKeySequence(key), self, activated=self.hide_to_icon)

        self.timer = QTimer(self, interval=150, timeout=self._show_stage)
        self.overlay = None  # app/overlay.py, when Blender's add-on draws outside: it owns the circle and F10
        self.blender_pid: int | None = None  # the Blender that last sent a work state (F10), even without the overlay
        self._quitting = False
        self.waiting: str | None = None  # a question from the overlay, asked once the fresh work state is in
        self._note("Blender에서 F10을 누르면 지금 작업 상태를 함께 보고 답해요.")

    # -- showing and hiding -----------------------------------------------------------
    def summon(self) -> None:
        self.icon.hide()
        self.show()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()

    def hide_to_icon(self) -> None:
        self.hide()
        if not (self.overlay and self.overlay.active):  # one circle: the overlay's, over Blender
            self.icon.show()

    def closeEvent(self, event):  # the window's X also goes to the corner icon; accept when quitting with Blender
        if self._quitting:
            event.accept()
            return
        event.ignore()
        self.hide_to_icon()

    def take_state(self, state: dict) -> None:
        """F10 in Blender: new work state, bring the window to the front (or the overlay's question box).
        A state the overlay asked for ("_quiet") only updates the state, then sends the waiting question."""
        quiet = bool(state.pop("_quiet", False))
        self.blender_pid = state.pop("_pid", None) or self.blender_pid
        if self.conversation.set_state(state):
            self._note("다른 파일이 열려서 대화를 새로 시작해요.")
        if quiet:
            self._ask_waiting()
        elif self.overlay and self.overlay.active:
            self.overlay.focus_ask()
        else:
            self.summon()

    def ask_soon(self, question: str) -> None:
        """From the overlay's question box: wait briefly for the work state it asked the add-on for, then ask."""
        self.waiting = question
        QTimer.singleShot(int(STATE_WAIT * 1000), self._ask_waiting)

    def _ask_waiting(self) -> None:
        question, self.waiting = self.waiting, None
        if question:
            self.ask(question)
            if self.pending is not None and self.pending.question == question:
                self.pending.from_overlay = True  # its answer also shows in the overlay's dialog
                self._show_stage()

    # -- asking -----------------------------------------------------------------------
    def ask(self, question: str) -> None:
        if self.pending is not None:  # one question at a time
            return
        self.input.clear()
        self._add_row(Bubble(question, mine=True), mine=True)
        turn = Turn(question, self.conversation.state, list(self.conversation.history))
        turn.bubble = Bubble("", mine=False)
        column = QWidget()
        col = QVBoxLayout(column)
        col.setContentsMargins(0, 0, 0, 0)
        col.addWidget(turn.bubble)
        turn.point_row = QHBoxLayout()
        col.addLayout(turn.point_row)
        buttons = QHBoxLayout()
        for text, verdict in (("해결됐어요", "solved"), ("안 됐어요", "not_solved")):
            button = QPushButton(text)
            button.clicked.connect(lambda _=False, v=verdict, b=button: self._verdict(turn, v, b))
            button.hide()
            buttons.addWidget(button)
            turn.buttons.append(button)
        buttons.addStretch()
        col.addLayout(buttons)
        self._add_row(column, mine=False)
        self.pending = turn
        # the engine's `last` is per thread (read-only); the waiting text reads `latest`, skipping the previous answer's
        turn.seen = getattr(self.engine, "latest", None)
        self._show_stage()
        self.timer.start()
        self.pool.submit(self._run, turn)

    def _get_engine(self):
        if self.engine is None:
            engine = self.engine_factory()
            if hasattr(engine, "warm"):
                engine.warm()
            self.engine = engine
        return self.engine

    def _run(self, turn: Turn) -> None:
        """Worker thread: stream the answer. Any failure (no key, no network...) is shown in the bubble."""
        try:
            engine = self._get_engine()
            text = ""
            for piece in engine.stream(turn.question, turn.state, turn.history):
                text += piece
                self.bridge.piece.emit(turn, text)
            turn.answer = text
            turn.marks, turn.dollars = dict(engine.last.marks), engine.last.dollars
            self.bridge.finished.emit(turn)
        except Exception as error:  # noqa: BLE001 - shown to the user, not hidden
            self.bridge.failed.emit(turn, f"{type(error).__name__}: {error}")

    def _show_stage(self) -> None:
        turn = self.pending
        if turn is None or turn.answer:
            return
        last = getattr(self.engine, "latest", None)
        if last is turn.seen:
            last = None
        elapsed = max(0, int(time.monotonic() - turn.started_at))
        text = f"{stage(last.marks if last else None, turn.state is not None)} ({elapsed}초)"
        turn.bubble.set_text("_" + text + "_")
        self.bridge.stage_changed.emit(turn, text)

    def _show_piece(self, turn: Turn, text: str) -> None:
        if text.strip():
            turn.answer = text
            turn.bubble.set_text(text)

    def _finish(self, turn: Turn) -> None:
        self.timer.stop()
        self.pending = None
        turn.bubble.set_text(turn.answer)
        self.conversation.add(turn.question, turn.answer)
        for button in turn.buttons:
            button.setVisible(FEEDBACK)
        for found in targets(turn.answer):
            button = QPushButton(f"{found['label']} 위치 보기")
            button.setToolTip("Blender 화면에서 이 자리에 테두리를 그려요")
            button.clicked.connect(lambda _=False, f=found, b=button: self._point(f, b))
            turn.point_row.addWidget(button)
        turn.point_row.addStretch()

    def _fail(self, turn: Turn, message: str) -> None:
        self.timer.stop()
        self.pending = None
        turn.bubble.set_text(f"답을 만들지 못했어요.\n\n`{message}`")

    # -- pointing at the Blender screen -------------------------------------------------
    def _point(self, found: dict, button: QPushButton) -> None:
        seq = self.pointer.point(found["target"])
        self.pointing[seq] = (button, found["label"])
        button.setEnabled(False)
        button.setText(f"{found['label']}: Blender에 보내는 중…")
        QTimer.singleShot(int(POINT_WAIT * 1000), lambda: self._no_reply(seq))

    def _pointed(self, seq: int, found: bool) -> None:
        if seq not in self.pointing:
            return
        button, label = self.pointing.pop(seq)
        button.setEnabled(True)
        button.setText(f"✓ {label} 표시했어요" if found else f"{label}: 지금 화면에 없어요(모드나 창이 다를 수 있어요)")

    def _no_reply(self, seq: int) -> None:
        if seq in self.pointing:
            button, label = self.pointing.pop(seq)
            button.setEnabled(True)
            button.setText(f"{label}: Blender가 답하지 않아요(Blender에서 F10을 눌러 주세요)")

    def _verdict(self, turn: Turn, verdict: str, chosen: QPushButton) -> None:
        append_log(self.log_path, log_record(turn.question, turn.answer, turn.state, verdict, turn.marks, turn.dollars))
        for button in turn.buttons:
            button.setEnabled(False)
        chosen.setText("✓ " + chosen.text())

    # -- rows -------------------------------------------------------------------------
    def _add_row(self, widget: QWidget, mine: bool) -> None:
        row = QHBoxLayout()
        if mine:  # the question hugs its text on the right, the answer takes most of the width
            widget.setMaximumWidth(320)
            row.addStretch(1)
            row.addWidget(widget)
        else:
            row.addWidget(widget, 5)
            row.addStretch(1)
        self.rows.addLayout(row)

    def _note(self, text: str) -> None:
        label = QLabel(text)
        label.setObjectName("note")
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignCenter)
        self.rows.addWidget(label)
