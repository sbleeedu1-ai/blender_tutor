"""The outside overlay (app/overlay.py, app/screen.py) and its link to the add-on (app/receiver.py /view, /command).
No Blender, keys or display: Qt runs offscreen. scripts/outside_check.py runs the same link against real Blender 5.2."""

import json
import os
import threading
import time
import urllib.request

import pytest

from app.receiver import TOKEN_HEADER, Mailbox, start_receiver
from app.screen import Frame, frame_from, mac_content
from tests.test_app import free_port


def request(port, path, body=None, token="secret"):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers={TOKEN_HEADER: token})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read())


@pytest.fixture
def link():
    views, mailbox, port = [], Mailbox(), free_port()
    server = start_receiver(port, "secret", lambda s: None, mailbox=mailbox, on_view=views.append)
    yield port, views, mailbox
    server.shutdown()
    server.server_close()


def test_view_reaches_the_app(link):
    port, views, _ = link
    assert request(port, "/view", {"window": {"pid": 1}, "practice": None}) == {"ok": True}
    assert views == [{"window": {"pid": 1}, "practice": None}]


def test_commands_wait_and_arrive_in_order(link):
    port, _, mailbox = link
    got = {}
    waiter = threading.Thread(target=lambda: got.update(request(port, "/command?after=0")))
    waiter.start()
    time.sleep(0.2)
    mailbox.send({"do": "press", "action": "next"})
    mailbox.send({"do": "state"})
    waiter.join(5)
    assert got["commands"][0] == {"do": "press", "action": "next"}
    again = request(port, f"/command?after={got['seq']}") if got["seq"] < 2 else {"commands": [], "seq": 2}
    assert [c["do"] for c in got["commands"] + again["commands"]] == ["press", "state"]


def test_commands_need_the_token(link):
    port, _, _ = link
    with pytest.raises(urllib.error.HTTPError) as error:
        request(port, "/command?after=0", token="wrong")
    assert error.value.code == 403


def test_frame_maps_blender_pixels_to_screen_points():
    # Retina Mac: 1600x900 points content, 3200x1800 Blender pixels; Blender's y grows upward
    frame = frame_from((100, 50, 1600, 900), (3200, 1800))
    assert frame == Frame(100, 50, 1600, 900, 2.0)
    assert frame.point(0, 0) == (100, 950)
    assert frame.rect([200, 100, 400, 200]) == (200, 800, 200, 100)  # top edge is pixel y 300
    assert frame_from(None, (1, 1)) is None


def test_mac_content_drops_the_title_bar():
    windows = [{"pid": 7, "layer": 0, "x": 10, "y": 30, "w": 1600, "h": 928},  # 28-point title bar
               {"pid": 7, "layer": 3, "x": 0, "y": 0, "w": 5000, "h": 5000},   # a menu, not the window
               {"pid": 8, "layer": 0, "x": 0, "y": 0, "w": 3000, "h": 3000}]
    assert mac_content(windows, 7, (3200, 1800)) == (10, 58, 1600, 900)
    assert mac_content(windows, 9, (3200, 1800)) is None


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture(scope="module")
def qapp():
    qapp = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    yield qapp
    for w in qapp.topLevelWidgets():
        w.close()
        w.deleteLater()
    qapp.processEvents()


def test_answer_in_the_dialog_is_one_short_sentence(qapp):
    from app.overlay import short_lines
    text = "포인터가 3D 화면 밖에 있어요. 가운데로 옮기세요.\n1. 옮기기\n2. 끌기"
    assert short_lines(text) == ("포인터가 3D 화면 밖에 있어요.", True)
    assert short_lines("1. **S**를 누르세요.") == ("S를 누르세요.", False)
    shown, more = short_lines("가" * 200)
    assert len(shown) <= 60 and more


VIEW = {
    "window": {"x": 0, "y": 0, "w": 1600, "h": 900, "pid": os.getpid(), "platform": "linux"},
    "host": [60, 87, 1253, 786], "highlights": [[100, 100, 50, 20]], "courses": [], "videos": [], "curriculum": None,
    "practice": {"name": "칼날 늘리기", "name_shown": "모양 · 칼날 늘리기", "count": "1 / 2", "lines": ["S를 눌러요"],
                 "key": "S", "mouse": False, "asking": False, "complete": False, "index": 0, "result": "sword.glb",
                 "steps": [{"name": "칼날 늘리기", "section": "모양", "done": False}, {"name": "색", "section": "색", "done": False}],
                 "bar": [[["now", 0.0]], [["next", 0.0]]], "detail": [["지금 할 일", [["text", "S를 눌러요"]]]],
                 "pointer": None, "unseen": 0, "course": "sword", "course_name": "검", "section": "모양", "buttons": []},
}


class Box:
    def __init__(self):
        self.sent = []

    def send(self, command):
        self.sent.append(command)


@pytest.fixture
def overlay(qapp, monkeypatch):
    from app import overlay as module
    from app import screen
    monkeypatch.setattr(screen, "front_pid", lambda platform=None: None)
    monkeypatch.setattr(screen, "activate", lambda pid, platform=None: None)
    # the fake Blender window is this test process, which has no window on Windows/Mac: map it the X11 way everywhere
    frame = screen.blender_frame
    monkeypatch.setattr(screen, "blender_frame", lambda window, dpr=1.0, platform=None: frame(window, dpr, "linux"))
    asked = []
    ov = module.Overlay(Box(), asked.append, lambda: None)
    ov.timer.stop()
    ov.asked = asked
    yield ov
    ov.hide_all()


def test_overlay_places_dialog_and_question_box_over_the_3d_view(overlay):
    overlay.take_view(json.loads(json.dumps(VIEW)))
    assert overlay.dialog.isVisible() and overlay.ask_box.isVisible() and not overlay.circle.isVisible()
    d, a = overlay.dialog.geometry(), overlay.ask_box.geometry()
    assert a.bottom() < d.top()                      # the question box sits right above the dialog
    assert 60 <= d.left() and d.right() <= 60 + 1253  # inside the 3D view
    assert overlay.layer.isVisible()


def test_buttons_send_presses_to_blender(overlay):
    overlay.take_view(json.loads(json.dumps(VIEW)))
    from app.overlay import IconButton
    kinds = [b.kind for b in overlay.dialog.findChildren(IconButton) if b.isVisible()]
    assert kinds[-3:] == ["bulb", "back", "next"]  # 11-30 user: [전구][◀] … [▶], no "다음" text
    nxt = next(b for b in overlay.dialog.findChildren(IconButton) if b.kind == "next")
    nxt.click()
    assert overlay.mailbox.sent[-1] == {"do": "press", "action": "next"}


def test_question_goes_to_the_engine_and_answer_shows_in_the_dialog(overlay):
    overlay.take_view(json.loads(json.dumps(VIEW)))
    overlay.ask("왜 안 돼요?")
    assert overlay.mailbox.sent[-1] == {"do": "state"} and overlay.asked == ["왜 안 돼요?"]
    overlay.show_answer("포인터를 가운데로 옮기세요.\n1. 다시 누르기")
    assert overlay.dialog.reply.text() == "포인터를 가운데로 옮기세요." and overlay.dialog.more.isVisibleTo(overlay.dialog)
    overlay.press("more")
    assert overlay.card_kind == "answer" and overlay.card.isVisible()


def test_fold_unfold_and_hide_when_stale(overlay):
    overlay.take_view(json.loads(json.dumps(VIEW)))
    overlay.press("fold")
    assert overlay.circle.isVisible() and not overlay.dialog.isVisible()
    overlay.press("unfold")
    assert overlay.dialog.isVisible()
    overlay.view_at -= 60
    overlay.place()
    assert not overlay.dialog.isVisible() and not overlay.layer.isVisible()


def test_no_course_shows_only_the_circle(overlay):
    overlay.take_view({**json.loads(json.dumps(VIEW)), "practice": None})
    assert overlay.circle.isVisible() and not overlay.dialog.isVisible()


def test_engine_reads_the_follow_along_step():
    """The add-on sends practice.state() with the work state; the answer engine now reads it (11-30 audit)."""
    from engine.state import state_text
    s = {"mode": "OBJECT", "active": "Cube", "selected": ["Cube"], "objects": [],
         "practice": {"course_name": "검 만들기", "step": 3, "steps": 9, "step_name": "칼날 늘리기", "op": 0, "ops": 2,
                      "operation": "S로 늘리기", "asking": False}}
    assert "Follow-along course: 검 만들기 · step 3/9 칼날 늘리기 · operation 1/2: S로 늘리기" in state_text(s)
    assert "Follow-along" not in state_text({k: v for k, v in s.items() if k != "practice"})


def test_alive_tells_a_running_process_from_a_gone_one():
    import subprocess
    import sys

    from app.screen import alive
    assert alive(os.getpid())
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait()
    assert not alive(child.pid) and not alive(0)


def test_app_quits_when_blender_is_gone(qapp, overlay, monkeypatch):
    """11-30 user: "블렌더 꺼지면 알아서 같이 꺼지는 구조가 아닌가?" The helper quits once the Blender it drew over exits."""
    from app import __main__ as main
    from app import screen

    class Bridge:
        def __init__(self):
            from PySide6.QtCore import QObject, Signal

            class B(QObject):
                view_received, piece, finished, failed = Signal(object), Signal(object, str), Signal(object), Signal(object, str)
            self.b = B()

    class Win:
        def __init__(self):
            self.bridge = Bridge().b
            self.icon = QtWidgets.QWidget()
            self.blender_pid = None

        def isVisible(self):
            return False

    quits = []
    monkeypatch.setattr(QtWidgets.QApplication, "quit", lambda: quits.append(1))
    main.connect_overlay(Win(), overlay)
    overlay.corner_timer.stop()
    overlay.take_view(json.loads(json.dumps(VIEW)))
    overlay.corner_timer.timeout.emit()
    assert not quits                                   # Blender (here: this test) is running
    monkeypatch.setattr(screen, "alive", lambda pid, platform=None: False)
    overlay.corner_timer.timeout.emit()
    assert quits == [1]


def test_window_rules_follow_the_front_app():
    """Old app's rules (window_rules.py, Mac-checked 11-13) kept: top / behind / hidden / keep."""
    from app.window_rules import Place, Screen, needs_move, place
    me, blender = 10, 20
    assert place(Screen(blender, False, blender, True), me) == Place.TOP
    assert place(Screen(me, False, blender, True), me) == Place.TOP
    assert place(Screen(None, False, blender, True), me) == Place.TOP      # Linux: cannot tell
    assert place(Screen(30, False, blender, True), me) == Place.BEHIND     # another app in front
    assert place(Screen(30, True, blender, True), me) == Place.KEEP        # the Dock: no blink
    assert place(Screen(0, False, blender, True), me) == Place.KEEP        # focus moving
    assert place(Screen(blender, False, blender, False), me) == Place.HIDDEN  # minimized
    assert needs_move(Place.TOP, 1, None) and not needs_move(Place.TOP, 2, (Place.TOP, 1))
    assert needs_move(Place.BEHIND, 2, (Place.BEHIND, 1)) and not needs_move(Place.KEEP, 1, None)


def test_other_app_in_front_hides_the_overlay_without_mac_stacking(overlay, monkeypatch):
    from app import macapi
    monkeypatch.setattr(macapi, "READY", False)
    monkeypatch.setattr(type(overlay), "_front", staticmethod(lambda: (5, 999999, False)))
    overlay.take_view(json.loads(json.dumps(VIEW)))
    assert not overlay.dialog.isVisible()
    monkeypatch.setattr(type(overlay), "_front", staticmethod(lambda: (5, 999999, True)))  # Dock: stays as it is
    overlay.place()
    assert not overlay.dialog.isVisible()
    monkeypatch.setattr(type(overlay), "_front", staticmethod(lambda: (5, os.getpid(), False)))
    overlay.place()
    assert overlay.dialog.isVisible()
