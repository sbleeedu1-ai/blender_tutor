"""Smoke test of the chat window with a fake engine (QT_QPA_PLATFORM=offscreen, no display or keys)."""

import json
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from app.window import Window  # noqa: E402


@pytest.fixture(scope="module")
def app():
    # One QApplication for the module, kept alive until every window is gone; a temporary one that is
    # garbage-collected while widgets live crashes Python at exit.
    qapp = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    yield qapp
    for w in qapp.topLevelWidgets():
        w.close()
        w.deleteLater()
    qapp.processEvents()


class FakeEngine:
    def __init__(self):
        self.last, self.calls = None, []

    def stream(self, question, state, history):
        self.calls.append((question, state, list(history)))
        self.last = type("Trace", (), {"marks": {"terms": 0.1, "embedded": 0.2}, "dollars": 0.001})()
        yield "`Tab`을 누르세요.\n\n근거: https://docs.blender.org/manual/en/5.2/"
        self.last.marks["first_text"] = 0.3
        self.last.marks["done"] = 0.4


def wait_until(app, cond, seconds=5.0):
    end = time.monotonic() + seconds
    while not cond() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    assert cond()


def test_ask_answer_feedback_and_reset(app, tmp_path, monkeypatch):
    """The feedback buttons are off until the service asks for consent (11-30 user, decisions D074); the path stays."""
    from app import window as window_mod
    monkeypatch.setattr(window_mod, "FEEDBACK", True)
    engine = FakeEngine()
    log = tmp_path / "feedback.jsonl"
    w = Window(lambda: engine, log)
    w.take_state({"mode": "OBJECT", "file": "sword.blend"})
    assert w.isVisible() and not w.icon.isVisible()

    w.input.setPlainText("편집 모드는 어떻게 가요?")
    QTest.keyClick(w.input, Qt.Key_Return)
    wait_until(app, lambda: w.pending is None)
    turn_buttons = [b for b in w.findChildren(QtWidgets.QPushButton) if b.text() == "해결됐어요"]
    assert turn_buttons and turn_buttons[0].isVisible()
    assert "docs.blender.org" in w.conversation.history[0]["a"]
    assert engine.calls[0][1] == {"mode": "OBJECT", "file": "sword.blend"}

    turn_buttons[0].click()
    line = json.loads(log.read_text(encoding="utf-8"))
    assert line["verdict"] == "solved" and line["timings"]["first_text"] == 0.3 and line["dollars"] == 0.001

    w.input.setPlainText("다음은요?")  # follow-up gets the history
    QTest.keyClick(w.input, Qt.Key_Return)
    wait_until(app, lambda: w.pending is None)
    assert [h["q"] for h in engine.calls[1][2]] == ["편집 모드는 어떻게 가요?"]

    w.take_state({"mode": "OBJECT", "file": "shield.blend"})  # another file: fresh conversation
    assert w.conversation.history == []

    QTest.keyClick(w.input, Qt.Key_Escape)
    assert not w.isVisible() and w.icon.isVisible()
    w.icon.clicked.emit()
    assert w.isVisible()
    w.pool.shutdown()


def test_shift_enter_adds_line(app):
    w = Window(FakeEngine, "unused.jsonl")
    w.input.setPlainText("첫 줄")
    w.input.moveCursor(w.input.textCursor().MoveOperation.End)
    QTest.keyClick(w.input, Qt.Key_Return, Qt.ShiftModifier)
    assert w.input.toPlainText() == "첫 줄\n" and w.pending is None
    w.pool.shutdown()


class MenuEngine(FakeEngine):
    def stream(self, question, state, history):
        self.last = type("Trace", (), {"marks": {}, "dollars": 0.0})()
        yield "1. 머리줄 `Object > Join`을 누릅니다.\n2. Location의 X 칸에 `0`을 넣어요."


def test_answer_places_become_buttons_that_point_blender(app, tmp_path):
    w = Window(MenuEngine, tmp_path / "log.jsonl")
    w.input.setPlainText("합치려면?")
    QTest.keyClick(w.input, Qt.Key_Return)
    wait_until(app, lambda: w.pending is None)
    buttons = {b.text(): b for b in w.findChildren(QtWidgets.QPushButton) if "위치 보기" in b.text()}
    assert list(buttons) == ["Object 메뉴 위치 보기", "Location 칸 위치 보기"]

    buttons["Object 메뉴 위치 보기"].click()
    assert w.pointer.wait(0, timeout=0) == {"seq": 1, "target": {"menu": ["VIEW3D_MT_object"]}}
    w.bridge.pointed.emit(1, True)  # what the receiver does when the add-on reports back
    wait_until(app, lambda: buttons["Object 메뉴 위치 보기"].text() == "✓ Object 메뉴 표시했어요")

    buttons["Location 칸 위치 보기"].click()
    w.bridge.pointed.emit(2, False)
    wait_until(app, lambda: "지금 화면에 없어요" in buttons["Location 칸 위치 보기"].text())


class ThreadLocalEngine:
    """Like engine.answer.Engine: `last` is a read-only per-thread property, `latest` the newest trace."""

    def __init__(self):
        import threading
        self._local, self.latest = threading.local(), None

    @property
    def last(self):
        return getattr(self._local, "trace", None)

    def stream(self, question, state, history):
        trace = self._local.trace = self.latest = type("Trace", (), {"marks": {"embedded": 0.2}, "dollars": 0.002})()
        yield "`Tab`을 누르세요."
        trace.marks["done"] = 0.4


def test_real_engine_shape_answers_twice(app, tmp_path):
    """11-26 Mac: the window set engine.last = None, which the real engine refuses (no setter): no answer at all."""
    engine = ThreadLocalEngine()
    w = Window(lambda: engine, tmp_path / "log.jsonl")
    for question in ("편집 모드는?", "다음은요?"):
        w.input.setPlainText(question)
        QTest.keyClick(w.input, Qt.Key_Return)
        wait_until(app, lambda: w.pending is None)
    answers = [b.text() for b in w.findChildren(QtWidgets.QPushButton) if b.text() == "해결됐어요"]
    assert len(answers) == 2 and [h["a"] for h in w.conversation.history] == ["`Tab`을 누르세요."] * 2
    w.pool.shutdown()


def test_feedback_buttons_are_hidden_by_default(app, tmp_path):
    from app import window as window_mod
    assert window_mod.FEEDBACK is False
    w = Window(lambda: FakeEngine(), tmp_path / "feedback.jsonl")
    w.take_state({"mode": "OBJECT", "file": "a.blend"})
    w.input.setPlainText("질문")
    QTest.keyClick(w.input, Qt.Key_Return)
    wait_until(app, lambda: w.pending is None)
    assert not any(b.isVisible() for b in w.findChildren(QtWidgets.QPushButton) if b.text() == "해결됐어요")
