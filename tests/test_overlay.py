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


def test_mac_frame_ignores_a_window_that_does_not_fit_the_screen_ratio():
    """11-30 Mac with Chrome open: the dialog shrank to a third and jittered. A lookup whose pixel ratio is off from the
    screen's must not move the overlay: pick the window that fits, or keep the last good frame."""
    from app import screen
    screen._last_mac.clear()
    main = {"pid": 7, "layer": 0, "x": 900, "y": 30, "w": 900, "h": 528}
    narrow = {"pid": 7, "layer": 0, "x": 900, "y": 30, "w": 1200, "h": 1200}  # bigger, but 1800 px / 1200 pt is not 2
    assert mac_content([main, narrow], 7, (1800, 1000), dpr=2.0) == (900, 58, 900, 500)
    good = screen.mac_frame([main], 7, (1800, 1000), 2.0)
    assert good.ratio == 2.0
    assert screen.mac_frame([dict(main, w=300)], 7, (1800, 1000), 2.0) == good  # a stale narrow lookup: keep the good one
    screen._last_mac.clear()
    assert screen.mac_frame([dict(main, w=300)], 7, (1800, 1000), 2.0).ratio == 6.0  # nothing better known yet
    # moved to an external screen (ratio 1) next to the Retina one: follow it, not the old place
    moved = screen.mac_frame([dict(main, x=3000, w=1800, h=1028)], 7, (1800, 1000), (2.0, 1.0))
    assert (moved.x, moved.ratio) == (3000, 1.0)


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
def overlay(qapp, tmp_path, monkeypatch):
    from app import macapi, screen
    from app import overlay as module
    monkeypatch.setattr(macapi, "READY", False)  # offscreen Qt winId is not a Cocoa NSView on Mac
    monkeypatch.setattr(screen, "front_pid", lambda platform=None: None)
    monkeypatch.setattr(screen, "activate", lambda pid, platform=None: None)
    # the fake Blender window is this test process, which has no window on Windows/Mac: map it the X11 way everywhere
    frame = screen.blender_frame
    monkeypatch.setattr(screen, "blender_frame", lambda window, dpr=1.0, platform=None, screens=(): frame(window, dpr, "linux"))
    asked = []
    ov = module.Overlay(Box(), asked.append, lambda: None, state_path=tmp_path / "overlay.json",
                        ime_check=lambda: False)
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
    # 11-30 user: the conversation sits as bubbles right above the question box; the dialog keeps the step
    log, ask = overlay.log.geometry(), overlay.ask_box.geometry()
    assert overlay.log.isVisible() and not overlay.dialog.answer.isVisible() and log.bottom() < ask.top()
    assert "포인터를 가운데로" in overlay.log.visible_text() and "왜 안 돼요?" in overlay.log.visible_text()
    for i in range(3):
        overlay.ask(f"질문 {i}")
        overlay.show_answer(f"답 {i}.\n둘째 줄.")
    assert "질문 0" not in overlay.log.visible_text() and overlay.log.more.isVisibleTo(overlay.log)  # latest turn only
    overlay.press("more")
    assert "왜 안 돼요?" in overlay.log.visible_text() and overlay.card_kind is None  # opens in place, no other window
    overlay.press("more")
    assert "질문 0" not in overlay.log.visible_text()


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


def test_helper_in_front_hands_the_keyboard_back_unless_asking(overlay, monkeypatch):
    """Mac check 11-30: from the 2nd press on the helper stayed the front app and Tab missed Blender."""
    import os
    import time

    from app import screen
    view = json.loads(json.dumps(VIEW))
    view["window"]["pid"] = blender = os.getpid() + 1  # the helper and Blender are two processes here
    overlay.take_view(view)
    qapp_process()  # hand-backs still queued from earlier tests
    overlay.asking_until = 0.0
    overlay.ask_box.edit.clearFocus()  # an earlier test typed a question
    given = []
    monkeypatch.setattr(screen, "activate", lambda pid, platform=None: given.append(pid))
    overlay._front_changed(os.getpid())
    qapp_process()
    assert given == [blender]
    overlay._front_changed(blender)  # Blender in front: nothing to hand back
    qapp_process()
    assert len(given) == 1
    overlay.asking_until = time.monotonic() + 5  # F10: the learner is going to the question box
    overlay._front_changed(os.getpid())
    qapp_process()
    assert len(given) == 1


def qapp_process():
    from PySide6.QtWidgets import QApplication
    QApplication.processEvents()


def test_dialog_keeps_its_size_from_step_to_step(overlay):
    """11-30 user: "창의 칸 크기가 움직이는 것 같다". A 1-line step, a 2-line step, "됐나요?" and the end all keep the
    dialog and the question box where they were."""
    seen = set()
    for change in ({"lines": ["S를 눌러요"]}, {"lines": ["S를 눌러요", "마우스를 움직여 크기를 맞춰요"]},
                   {"lines": ["휠을 앞으로 굴려요"], "mouse": True}, {"asking": True}, {"complete": True}):
        view = json.loads(json.dumps(VIEW))
        view["practice"].update(change)
        overlay.take_view(view)
        seen.add((overlay.dialog.geometry().getRect(), overlay.ask_box.geometry().getRect()))
    assert len(seen) == 1, seen


def test_character_walks_to_the_frame_and_stays_inside(overlay):
    """11-30 user: the character points wherever there is an orange frame, on every step."""
    view = json.loads(json.dumps(VIEW))
    view["practice"]["pointer"] = {"box": [100, 100, 50, 20], "say": "여기"}
    overlay.take_view(view)
    layer = overlay.layer
    layer.repaint()
    first = layer.at
    view["practice"]["pointer"] = {"box": [900, 500, 50, 20], "say": "여기"}
    overlay.take_view(view)
    assert layer.walk.isActive()  # it slides, it does not jump
    for _ in range(80):
        layer._step()
    assert layer.at != first and not layer.walk.isActive()
    x, y = layer.at
    assert 0 <= x <= layer.width() and 0 <= y <= layer.height()


def test_menu_card_has_no_built_in_video_list_and_fits(overlay):
    """11-30 user: the learner brings the video (no list baked in); nothing is cut on the right."""
    from PySide6.QtWidgets import QComboBox, QLineEdit
    view = json.loads(json.dumps(VIEW))
    view["videos"] = [{"n": 1, "title": "x" * 80, "length": "1:00"}]
    overlay.take_view(view)
    overlay.press("menu")
    card = overlay.card
    assert card.isVisible()
    assert not [c for c in card.findChildren(QComboBox) if c.count() > 0 and c.itemText(1).startswith("x")]
    assert any(e.placeholderText() for e in card.findChildren(QLineEdit))
    inner = card.scroll.widget()
    assert inner.width() <= card.scroll.viewport().width()


def test_small_blender_window_keeps_every_piece_inside_and_still(overlay):
    """11-30 user screen: with a small Blender window the card and the quick questions hung over Chrome, and the
    pieces kept jumping. Everything stays inside Blender's window, and placing again moves nothing."""
    view = json.loads(json.dumps(VIEW))
    view["window"].update({"x": 300, "y": 400, "w": 700, "h": 420})
    view["host"] = [20, 40, 420, 340]  # a narrow 3D view
    overlay.take_view(view)
    overlay.press("menu")
    win = (300, 400, 300 + 700, 400 + 420)
    pieces = [w for w in (overlay.dialog, overlay.ask_box, overlay.card) if w.isVisible()]
    assert overlay.card in pieces
    first = [w.geometry().getRect() for w in pieces]
    for w in pieces:
        r = w.geometry()
        assert win[0] <= r.left() and r.right() <= win[2] and win[1] <= r.top() and r.bottom() <= win[3], (w, r)
    for _ in range(3):
        overlay.place()
    assert [w.geometry().getRect() for w in pieces] == first


def test_character_spot_avoids_the_dialog_other_frames_and_edges(qapp):
    """11-30 user: the character got stuck on edges and its bubble hid values. The scored spot stays in the 3D view,
    off the dialog and other frames, and says why when it cannot."""
    from PySide6.QtCore import QRectF

    from app.overlay import BUDDY, place_buddy
    host, bounds = QRectF(0, 0, 1000, 700), QRectF(0, 0, 1300, 800)
    dialog = QRectF(120, 560, 760, 130)
    other = QRectF(470, 330, 60, 40)
    target = QRectF(470, 260, 60, 40)  # the frame; another frame right under it
    got = place_buddy(target, host, bounds, [other], [dialog], (160, 30))
    me = QRectF(got["x"], got["y"], BUDDY, BUDDY)
    assert host.contains(me) and not me.intersects(dialog) and not me.intersects(other) and not me.intersects(target)
    assert got["why"] == [] and got["score"] < 150
    edge = place_buddy(QRectF(1010, 40, 60, 30), host, bounds, [], [dialog], (160, 30))  # a button right of the 3D view
    assert host.contains(QRectF(edge["x"], edge["y"], BUDDY, BUDDY))  # it stands inside the 3D view, not on buttons


def test_surfaces_stay_out_of_mission_control(monkeypatch):
    """Mac recording 11-30: Mission Control laid the question box and dialog out as loose windows beside Blender."""
    from app import macapi

    class Win:
        behavior = (1 << 2) | (1 << 5) | (1 << 7)  # Managed, ParticipatesInCycle, FullScreenPrimary, as Qt may leave it

        def collectionBehavior(self):
            return self.behavior

        def setCollectionBehavior_(self, b):
            self.behavior = b

    win = Win()
    monkeypatch.setattr(macapi, "_own", lambda n: win)
    macapi.stay_with_blender(7)
    assert win.behavior == (1 << 3) | (1 << 6) | (1 << 8)  # Transient, IgnoresCycle, FullScreenAuxiliary only


def test_open_map_follows_a_curriculum_change(overlay, monkeypatch):
    """11-30 Mac: pressing a unit on the map changed nothing on screen. The add-on moved ▶, but the open card was only
    redrawn when the course step changed. A new curriculum view must redraw it."""
    overlay.take_view(json.loads(json.dumps(VIEW)))
    overlay.card_kind = "menu"
    drawn = []
    monkeypatch.setattr(overlay.card, "show_menu", lambda view: drawn.append(view.get("curriculum")))
    overlay.take_view({**json.loads(json.dumps(VIEW)), "curriculum": {"next": "F03"}})
    overlay.take_view({**json.loads(json.dumps(VIEW)), "curriculum": {"next": "F06"}})
    assert drawn == [{"next": "F03"}, {"next": "F06"}]


def test_log_makes_manual_links_clickable():
    from app.overlay import _links
    url = "https://docs.blender.org/manual/en/5.2/modeling/modifiers/generate/mirror.html"
    assert _links(f"근거: <{url}>.") == f'근거: &lt;<a href="{url}">{url}</a>&gt;.'
    assert _links("a < b") == "a &lt; b"


def test_open_log_keeps_where_the_reader_scrolled(overlay):
    """place() lays the strip out every 150 ms; that must not pull an open strip back to the bottom (review 11-30)."""
    overlay.take_view(json.loads(json.dumps(VIEW)))
    for i in range(40):
        overlay.ask(f"질문 {i}")
        overlay.show_answer(f"답 {i}\n둘째 줄\n셋째 줄")
    overlay.press("more")
    bar = overlay.log.scroll.verticalScrollBar()
    assert bar.maximum() > 0 and bar.value() == bar.maximum()  # opens at the newest line
    bar.setValue(0)
    overlay.place()
    overlay.place()
    assert bar.value() == 0
    overlay.ask("새 질문")
    assert bar.value() == bar.maximum()  # a new line brings it down again


def test_menu_card_shows_only_the_current_units_review(overlay):
    """11-30 Mac: the card for P03 still listed D2a's 작품 검사 results."""
    cur = {"goals": [{"id": "basic", "name": "기초만"}], "goal": "basic", "path": [0, 1], "map": [],
           "next": {"id": "P03", "name": "포트폴리오", "goal": "", "check": [], "action": "self", "value": None},
           "review": {"unit": "D2a", "name": "로우폴리", "results": [{"ok": True, "text": "UV가 있다"}]}}
    overlay.card.show_menu({**json.loads(json.dumps(VIEW)), "curriculum": cur})
    from PySide6.QtWidgets import QLabel
    assert not any("UV가 있다" in w.text() for w in overlay.card.findChildren(QLabel))
    cur["review"]["unit"] = "P03"
    overlay.card.show_menu({**json.loads(json.dumps(VIEW)), "curriculum": cur})
    assert any("UV가 있다" in w.text() for w in overlay.card.findChildren(QLabel))
    cur["review"].update(unit="D2a", passed=True)  # a pass moves next on: one line, not the old list
    overlay.card.show_menu({**json.loads(json.dumps(VIEW)), "curriculum": cur})
    texts = [w.text() for w in overlay.card.findChildren(QLabel)]
    assert not any("UV가 있다" in t for t in texts) and any("D2a 로우폴리 작품 검사 통과" in t for t in texts)


def test_dialog_spot_maps_ratio_and_clamps_to_bounds():
    """Pure position math (no Qt widget needed): ratio -> point, window move/resize, and clamping inside bounds."""
    from app.overlay import MARGIN, dialog_ratio, dialog_spot
    host = (60.0, 27.0, 1253.0, 786.0)
    bounds = (0.0, 0.0, 1600.0, 900.0)
    size = (760.0, 130.0)
    # Default (None): bottom centre of host
    assert dialog_spot(host, None, size, bounds, above=38.0) == (round(60 + (1253 - 760) / 2), round(27 + 786 - 130 - MARGIN))
    # Round-trip from arbitrary spot inside host
    ratio = dialog_ratio(host, (180.0, 260.0), size)
    assert dialog_spot(host, ratio, size, bounds, above=38.0) == (180, 260)
    # Moving Blender window shifts dialog by the exact same delta
    shifted_host = (260.0, 127.0, 1253.0, 786.0)
    shifted_bounds = (200.0, 100.0, 1600.0, 900.0)
    assert dialog_spot(shifted_host, ratio, size, shifted_bounds, above=38.0) == (380, 360)
    # Clamps inside Blender bounds (including room above for the question box)
    assert dialog_spot(host, (-5.0, -5.0), size, bounds, above=38.0) == (MARGIN, MARGIN + 38)
    assert dialog_spot(host, (5.0, 5.0), size, bounds, above=38.0) == (1600 - 760 - MARGIN, 900 - 130 - MARGIN)


def test_offset_save_and_load_round_trip(tmp_path):
    from app.overlay import load_offset, save_offset
    path = tmp_path / "overlay.json"
    assert load_offset(path) is None
    path.write_text("not json", encoding="utf-8")
    assert load_offset(path) is None
    path.write_text(json.dumps({"other": 1}), encoding="utf-8")
    save_offset(path, (0.3125, 0.625))
    assert load_offset(path) == (0.3125, 0.625)
    assert json.loads(path.read_text(encoding="utf-8"))["other"] == 1
    save_offset(path, None)
    assert load_offset(path) is None


def test_drag_handle_moves_group_persists_survives_place_and_resets_on_double_click(overlay, tmp_path, monkeypatch):
    """Dragging the top-left grip moves dialog + ask_box + log + card together, stays put across repeated place() ticks,
    hands keyboard focus back to Blender, persists to overlay.json, and resets on double-click."""
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    from app import overlay as module
    from app import screen

    given = []
    monkeypatch.setattr(screen, "activate", lambda pid, platform=None: given.append(pid))
    view = json.loads(json.dumps(VIEW))
    overlay.take_view(view)
    overlay.ask("질문")
    overlay.show_answer("답변 한 줄")
    overlay.press("menu")
    qapp_process()
    given.clear()

    before = {name: getattr(overlay, name).pos().toTuple() for name in ("dialog", "ask_box", "log", "card")}
    grip = overlay.dialog.grip
    start = QPointF(400.0, 600.0)
    moved = QPointF(280.0, 540.0)  # dx = -120, dy = -60 (keeps room for dialog + ask + log + card)

    grip.mousePressEvent(QMouseEvent(QEvent.MouseButtonPress, QPointF(10, 10), start, Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
    grip.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, QPointF(10, 10), moved, Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
    qapp_process()
    assert len(given) >= 1  # give_back() called while dragging
    after_move = len(given)
    grip.mouseReleaseEvent(QMouseEvent(QEvent.MouseButtonRelease, QPointF(10, 10), moved, Qt.LeftButton, Qt.NoButton, Qt.NoModifier))
    qapp_process()
    assert len(given) > after_move  # give_back() called after dragging

    after = {name: getattr(overlay, name).pos().toTuple() for name in ("dialog", "ask_box", "log", "card")}
    for name in ("dialog", "ask_box", "log", "card"):
        assert after[name] == (before[name][0] - 120, before[name][1] - 60), (name, before[name], after[name])

    # Repeated 150ms place() ticks must not snap back
    for _ in range(5):
        overlay.place()
    assert {name: getattr(overlay, name).pos().toTuple() for name in ("dialog", "ask_box", "log", "card")} == after

    # Reloaded overlay respects saved position
    saved = module.load_offset(overlay.state_path)
    assert saved is not None
    reloaded = module.Overlay(Box(), lambda _q: None, lambda: None, state_path=overlay.state_path,
                              ime_check=lambda: False)
    reloaded.timer.stop()
    try:
        reloaded.take_view(json.loads(json.dumps(VIEW)))
        assert reloaded.dialog.pos().toTuple() == after["dialog"]
    finally:
        reloaded.hide_all()

    # Double-click resets to default bottom centre and clears overlay.json
    grip.mouseDoubleClickEvent(QMouseEvent(QEvent.MouseButtonDblClick, QPointF(10, 10), moved, Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
    assert overlay.dialog_offset is None
    assert module.load_offset(overlay.state_path) is None
    assert overlay.dialog.pos().toTuple() == before["dialog"]


def test_drag_to_top_keeps_log_and_card_inside_blender_window(overlay):
    """Dragging dialog to the top edge flips log/card below instead of hanging past the top of Blender's window."""
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    view = json.loads(json.dumps(VIEW))
    overlay.take_view(view)
    overlay.ask("질문")
    overlay.show_answer("답변")
    overlay.press("menu")
    grip = overlay.dialog.grip
    start = QPointF(500.0, 700.0)
    far_top = QPointF(500.0, -500.0)
    grip.mousePressEvent(QMouseEvent(QEvent.MouseButtonPress, QPointF(10, 10), start, Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
    grip.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, QPointF(10, 10), far_top, Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
    grip.mouseReleaseEvent(QMouseEvent(QEvent.MouseButtonRelease, QPointF(10, 10), far_top, Qt.LeftButton, Qt.NoButton, Qt.NoModifier))
    for w in (overlay.dialog, overlay.ask_box, overlay.log, overlay.card):
        r = w.geometry()
        assert 0 <= r.left() and r.right() <= 1600 and 0 <= r.top() and r.bottom() <= 900, (w, r)


def test_folded_circle_ring_timer_start_stop_and_click(overlay):
    """Collapsed circle: 3px orange ring, <=15fps idle timer starts on show and stops on hide/unfold/pause,
    ring pulses on appear then settles, and clicking still expands."""
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QImage, QMouseEvent

    # First launch with no course: circle appears and timer starts
    overlay.take_view({**json.loads(json.dumps(VIEW)), "practice": None})
    circle = overlay.circle
    assert circle.isVisible() and circle.anim.isActive()
    assert circle.anim.interval() >= 66  # 15 fps or less (100 ms = 10 fps)

    # Ring pulse is active on appear, then settles to (1.0, 0.0)
    appeared = circle._appeared_at
    assert appeared is not None
    alpha_mid, expand_mid = circle._pulse_state(appeared + circle.PULSE_PERIOD * 0.5)
    assert alpha_mid == pytest.approx(1.0) and expand_mid > 0.0
    assert circle._pulse_state(appeared + circle.PULSE_COUNT * circle.PULSE_PERIOD + 0.1) == (1.0, 0.0)

    # Bob is subtle (~2px) and pausable (pause stops timer)
    assert abs(circle._bob_offset(circle.BOB_PERIOD * 0.5)) == pytest.approx(circle.BOB_PX)
    circle.set_paused(True)
    assert not circle.anim.isActive() and circle._bob_offset(circle.BOB_PERIOD * 0.5) == 0.0
    circle.set_paused(False)
    assert circle.anim.isActive()

    # Orange ring (#FFA63D) surrounds top, bottom, left and right of the circle
    img = QImage(circle.size(), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    circle.render(img)
    cx = circle.width() - circle.D // 2 - circle.PAD
    cy = circle.PAD + circle.D // 2
    r = circle.D // 2
    for px, py in ((cx, cy - r), (cx, cy + r), (cx - r, cy), (cx + r, cy)):
        samples = [img.pixelColor(px + dx, py + dy) for dx in range(-2, 3) for dy in range(-2, 3)
                   if 0 <= px + dx < img.width() and 0 <= py + dy < img.height()]
        assert any(c.red() > 200 and 120 < c.green() < 200 and c.blue() < 100 and c.alpha() > 100 for c in samples), (px, py)

    # Clicking the circle expands the overlay and stops the circle timer
    click_x = circle.width() - circle.D / 2 - circle.PAD
    circle.mousePressEvent(QMouseEvent(QEvent.MouseButtonPress, QPointF(click_x, cy), QPointF(click_x, cy),
                                       Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
    assert not circle.isVisible() and not circle.anim.isActive() and overlay.dialog.isVisible()

    # Collapsing restarts the timer; hiding the overlay stops it
    overlay.press("fold")
    assert circle.isVisible() and circle.anim.isActive()
    overlay.hide_all()
    assert not circle.isVisible() and not circle.anim.isActive()


def test_keycap_renders_raised_orange_bottom_edge_and_preserves_text(overlay):
    """Shortcut keys render as raised keycaps (rounded dark box, light border, orange bottom edge) in dialog and detail card."""
    import base64
    import re

    from PySide6.QtGui import QImage

    from app.overlay import Keycap, keycap_html

    for line, key in (("S를 눌러 크기를 맞춰요", "S"), ("⌘ + R을 눌러 루프를 잘라요", "⌘ + R")):
        rendered = keycap_html(line, key)
        assert f'alt="{key}"' in rendered
        assert line.replace(key, "") in re.sub(r"<img [^>]+>", "", rendered)
        m = re.search(r'src="data:image/png;base64,([^"]+)"', rendered)
        assert m, rendered
        img = QImage()
        assert img.loadFromData(base64.b64decode(m.group(1)), "PNG")
        # Bottom edge rows contain orange (#FFA63D)
        mid_x = img.width() // 2
        bottom_px = [img.pixelColor(mid_x, y) for y in range(img.height() - 6, img.height())]
        assert any(c.red() > 220 and 140 < c.green() < 190 and c.blue() < 90 and c.alpha() > 200 for c in bottom_px)
        # Top edge has no orange bleed
        top_px = img.pixelColor(mid_x, 0)
        assert not (top_px.red() > 200 and top_px.blue() < 100)

    # Detail card shows Keycap widgets for ops and rich keycap for "지금 할 일"
    view = json.loads(json.dumps(VIEW))
    view["practice"]["detail"] = [
        ["지금 할 일", [["text", "S를 눌러 크기를 맞춰요"]]],
        ["이 단계의 조작", [["op", "now", "크기 조절", "S"], ["op", "next", "루프 자르기", "⌘ + R"]]],
    ]
    overlay.take_view(view)
    overlay.press("detail")
    caps = overlay.card.findChildren(Keycap)
    assert [(c.key, c.active) for c in caps] == [("S", True), ("⌘ + R", False)]


def test_strip_opacity_shadow_summary_refs_hidden_and_bubble_toggle(overlay):
    """Bubbles: no outer plate, right grey user bubble / left black answer bubble (50-70% opacity), text shadow,
    complete-sentence summary (no '...'), '근거:' hidden from body, right-bottom chip toggles readable-title RefBubble."""
    from PySide6.QtWidgets import QGraphicsDropShadowEffect

    from app.hud import S
    from app.overlay import ref_title_and_path, split_answer_refs, summarize_answer

    assert 0.5 <= S.LOG_BG[3] <= 0.7 and 0.5 <= S.LOG_Q_BG[3] <= 0.7

    body, urls = split_answer_refs("첫째 줄.\n둘째 줄.\n셋째 줄.\n근거: 없음")
    assert body == ["첫째 줄.", "둘째 줄.", "셋째 줄."] and urls == []

    # 8c: complete sentences only, never mid-sentence '...' truncation
    long_second = "1. " + "가" * 160 + " 해 보세요."
    summary, more = summarize_answer(["원점을 먼저 맞추세요.", long_second], max_sentences=2, max_chars=120)
    assert summary == ["원점을 먼저 맞추세요."] and more is True
    assert "..." not in "".join(summary) and "…" not in "".join(summary)

    overlay.take_view(json.loads(json.dumps(VIEW)))
    overlay.ask("왜 안 보이나요?")
    overlay.show_answer("첫째 줄 요약입니다.\n둘째 줄 요약입니다.\n셋째 줄 본문입니다.\n넷째 줄 본문입니다.\n근거: 없음")
    assert len(overlay.log.bubbles) == 2  # only latest Q + latest A
    q_bub, a_bub = overlay.log.bubbles
    assert q_bub.mine is True and a_bub.mine is False
    assert q_bub.bg_color() == S.LOG_Q_BG and a_bub.bg_color() == S.LOG_BG
    for bub in (q_bub, a_bub):
        effect = bub.label.graphicsEffect()
        assert isinstance(effect, QGraphicsDropShadowEffect) and effect.blurRadius() > 0
    assert "첫째 줄 요약입니다." in overlay.log.visible_text() and "둘째 줄 요약입니다." in overlay.log.visible_text()
    assert "셋째 줄 본문입니다." not in overlay.log.visible_text()
    assert "근거" not in overlay.log.visible_text()
    assert overlay.log.more.isVisibleTo(overlay.log)
    assert not overlay.log.refs_btn.isVisibleTo(overlay.log)
    assert not overlay.ref_bubble.isVisible()

    # Expanding shows full body with older turns dimmed and newest crisp, capped at half screen height
    overlay.press("more")
    assert "넷째 줄 본문입니다." in overlay.log.visible_text() and "근거" not in overlay.log.visible_text()
    assert overlay.log.height() <= VIEW["window"]["h"] * 0.5
    overlay.press("more")

    # Answer with 2 reference links: hidden from body, shown in right-bottom chip (2) and right-side bubble with readable titles
    u1 = "https://docs.blender.org/manual/en/5.2/scene_layout/object/editing/transform/control/axis_locking.html"
    u2 = "https://docs.blender.org/manual/en/5.2/modeling/meshes/editing/mesh/normals.html"
    assert ref_title_and_path(u1)[0] == "축 고정 (Axis Locking)"
    overlay.ask("미러가 이상해요")
    overlay.show_answer(f"원점을 가운데로 맞추세요.\nClipping을 켜세요.\n세부 설명입니다.\n근거: <{u1}>, <{u2}>")
    assert "근거" not in overlay.log.visible_text() and u1 not in overlay.log.visible_text()
    assert overlay.log.refs_btn.isVisibleTo(overlay.log) and overlay.log.refs_btn.text() == "2"
    assert not overlay.ref_bubble.isVisible()

    # Expanded turns: earlier turn is dimmed (old=True), latest turn is crisp (old=False)
    overlay.press("more")
    assert overlay.log.bubbles[0].old is True and overlay.log.bubbles[-1].old is False
    overlay.press("more")

    # Clicking chip opens right-side bubble with readable titles linking to official 5.2 manual URLs
    overlay.log.refs_btn.click()
    assert overlay.ref_bubble.isVisible()
    assert overlay.ref_bubble.urls == [u1, u2]
    assert "축 고정 (Axis Locking)" in overlay.ref_bubble.body.text()
    assert u1 in overlay.ref_bubble.body.text() and u2 in overlay.ref_bubble.body.text()
    assert overlay.ref_bubble.x() >= overlay.log.x() + overlay.log.width()
    overlay.log.refs_btn.click()
    assert not overlay.ref_bubble.isVisible()


def test_curriculum_done_unit_shows_replay_button(overlay):
    """Selecting a completed (✓) unit shows [▶ 다시 하기] in the top curriculum card and hides [했어요]."""
    from app.overlay import IconButton
    base = {"goals": [{"id": "basic", "name": "기초만"}], "goal": "basic", "path": [1, 12], "map": [],
            "next": {"id": "F00", "name": "화면", "goal": "화면 돌리기", "check": ["돌릴 수 있다"],
                     "action": "course", "value": "sword", "course_name": "검", "step": "view-navigate",
                     "review": False, "done": True}}
    overlay.card.show_menu({**json.loads(json.dumps(VIEW)), "curriculum": base})
    texts = [b.text() for b in overlay.card.findChildren(IconButton)]
    assert "다시 하기" in texts and "따라 하기" not in texts and "했어요" not in texts
    base["next"]["done"] = False
    overlay.card.show_menu({**json.loads(json.dumps(VIEW)), "curriculum": base})
    texts2 = [b.text() for b in overlay.card.findChildren(IconButton)]
    assert "따라 하기" in texts2 and "했어요" in texts2


def test_open_menu_steps_character_outside_right_and_dims_occluding_overlay(overlay):
    """When a Blender menu is open: character steps strictly outside the menu (right side first) pointing at the
    highlighted row, and any overlay surface covering that highlight dims (and becomes click-through on Mac)."""
    from PySide6.QtCore import QRectF

    from app.hud import S
    from app.overlay import BUDDY, menu_rects, place_buddy

    host = QRectF(0, 0, 1200, 800)
    bounds = QRectF(0, 0, 1400, 850)
    btn = QRectF(100, 10, 60, 24)
    menu_r, hi_r = menu_rects(btn, menu_row=4, menu_rows=10, bounds=bounds)
    got = place_buddy(hi_r, host, bounds, [menu_r], [], (120, 28), menu_rect=menu_r)
    me = QRectF(got["x"], got["y"], BUDDY, BUDDY)
    assert me.left() >= menu_r.right() and not me.intersects(menu_r)
    assert not got["bubble_left"]  # bubble stays to the right, never back over the menu

    # Near the right edge of Blender: steps outside to the left of the menu, still never covering menu items
    right_btn = QRectF(1100, 10, 60, 24)
    menu_r2, hi_r2 = menu_rects(right_btn, menu_row=3, menu_rows=8, bounds=bounds)
    got2 = place_buddy(hi_r2, host, bounds, [menu_r2], [], (120, 28), menu_rect=menu_r2)
    me2 = QRectF(got2["x"], got2["y"], BUDDY, BUDDY)
    assert me2.right() <= menu_r2.left() and not me2.intersects(menu_r2) and got2["bubble_left"]

    # Overlay surface covering the blue highlight dims; closing the menu restores opacity 1.0
    view = json.loads(json.dumps(VIEW))
    # Header button near x=350 (above card/dialog) with open menu extending down over the open card
    view["practice"]["pointer"] = {"box": [350, 850, 60, 24], "say": "여기서 골라요",
                                   "menu": True, "menu_open": True, "menu_row": 10, "menu_rows": 18}
    overlay.take_view(view)
    overlay.press("menu")
    assert overlay.card.isVisible()
    assert overlay.card in overlay._dimmed
    assert overlay.card.windowOpacity() == pytest.approx(S.MENU_DIM_OPACITY, abs=0.01)

    view["practice"]["pointer"]["menu_open"] = False
    overlay.take_view(view)
    assert overlay.card not in overlay._dimmed
    assert overlay.card.windowOpacity() == pytest.approx(1.0, abs=0.01)


def test_point3d_targets_projection_and_hides_hint_when_unavailable(overlay):
    """3D targets (top face, vertex, object, light) project to window coordinates when inside the 3D view;
    off-screen or failed projections return None and hide the '캐릭터가 가리키는 곳' hint line."""
    import sys
    from pathlib import Path
    from types import SimpleNamespace

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "addon" / "blender_tutor"))
    import point3d

    assert point3d.target_kind({"menu": "없음", "what": "위쪽 면 하나 고르기", "detect": [["고른 면 수", 1]]}) == "top_face"
    assert point3d.target_kind({"menu": "없음", "what": "정육면체 고르기", "detect": []}) == "object"
    assert point3d.target_kind({"menu": "없음", "what": "빛 고르기", "detect": [["고른 것 종류", "LIGHT"]]}) == "light"
    assert point3d.target_kind({"menu": "Object > Delete", "what": "정육면체 지우기", "detect": []}) is None

    top = point3d.pick_face_center([((0, 0, -1), (0, 0, -1)), ((0, 0, 1), (0, 0, 1)), ((1, 0, 0), (1, 0, 0))], top=True)
    assert top == (0, 0, 1)

    # Timer context has view_layer.objects.active (not active_object): must pick the active mesh over earlier scene meshes
    m1 = SimpleNamespace(name="Cube", type="MESH", visible_get=lambda: True)
    m2 = SimpleNamespace(name="Cylinder", type="MESH", visible_get=lambda: True)
    timer_ctx = SimpleNamespace(view_layer=SimpleNamespace(objects=SimpleNamespace(active=m2)),
                                scene=SimpleNamespace(objects=[m1, m2]))
    assert point3d._mesh_object(timer_ctx) is m2

    reg = SimpleNamespace(x=60, y=80, width=800, height=600)
    assert point3d.project_to_window((0, 0, 1), reg, object(), projector=lambda _r, _v, _p: (400.0, 300.0)) == (448, 368, 24, 24)
    assert point3d.project_to_window((0, 0, 1), reg, object(), projector=lambda _r, _v, _p: (-10.0, 300.0)) is None
    assert point3d.project_to_window((0, 0, 1), reg, object(), projector=lambda _r, _v, _p: (900.0, 300.0)) is None
    assert point3d.project_to_window((0, 0, 1), reg, object(), projector=lambda _r, _v, _p: None) is None
    assert point3d.project_to_window((0, 0, 1), reg, object(),
                                     projector=lambda _r, _v, _p: (_ for _ in ()).throw(RuntimeError("boom"))) is None

    # Overlay dialog shows the 3D hint line when target3d pointer exists, and hides it when pointer is None
    view = json.loads(json.dumps(VIEW))
    view["practice"]["pointer"] = {"box": [448, 368, 24, 24], "say": "윗면", "menu": False, "menu_open": False, "target3d": True}
    overlay.take_view(view)
    assert "캐릭터가 가리키는 곳" in overlay.dialog.body.text()
    view["practice"]["pointer"] = None
    overlay.take_view(view)
    assert "캐릭터가 가리키는 곳" not in overlay.dialog.body.text()


def test_dialog_shows_already_met_badge_when_revisiting(overlay):
    """Going back to an already-satisfied step displays '이미 됐어요 ✓' (or '됐어요 ✓' when redone) inside Dialog
    without changing dialog height or overlapping outside panels."""
    from app.hud import S
    view = json.loads(json.dumps(VIEW))
    overlay.take_view(view)
    h_before = overlay.dialog.height()
    assert not overlay.dialog.done_badge.isVisible()
    view["practice"]["already_met"] = True
    view["practice"]["revisit_state"] = "already"
    overlay.take_view(view)
    assert overlay.dialog.done_badge.isVisible() and overlay.dialog.done_badge.text() == S.ALREADY_MET
    assert overlay.dialog.height() == h_before
    # Badge sits strictly inside the Dialog box
    badge_r = overlay.dialog.done_badge.geometry()
    assert 0 <= badge_r.left() and badge_r.right() <= overlay.dialog.width()
    # After condition is cleared (e.g. Cmd+Z), badge hides; once redone, shows '됐어요 ✓'
    view["practice"]["already_met"] = False
    view["practice"]["revisit_state"] = ""
    overlay.take_view(view)
    assert not overlay.dialog.done_badge.isVisible()
    view["practice"]["already_met"] = True
    view["practice"]["revisit_state"] = "done"
    overlay.take_view(view)
    assert overlay.dialog.done_badge.isVisible() and overlay.dialog.done_badge.text() == S.REVISIT_DONE


def test_popup_menu_hides_orange_frame_and_submenu_moves_character(overlay):
    """1 & 2c: opening a popup menu hides the orange highlight frame immediately and restores it when closed;
    nested submenus shift the character beside the active submenu item."""
    from PySide6.QtCore import QRectF

    from app.overlay import menu_rects

    view = json.loads(json.dumps(VIEW))
    view["highlights"] = [[100, 850, 60, 24]]
    view["practice"]["pointer"] = {
        "box": [100, 850, 60, 24], "say": "여기를 눌러요", "menu": True,
        "menu_open": True, "menu_wrong": False, "menu_row": 2, "menu_rows": 10, "menu_depth": 0,
    }
    overlay.take_view(view)
    assert overlay.layer.boxes == []  # orange frame hidden while menu is open

    bounds = QRectF(0, 0, 1600, 900)
    btn = QRectF(100, 26, 60, 24)
    m0, h0 = menu_rects(btn, 2, 10, bounds, depth=0)
    m1, h1 = menu_rects(btn, 3, 8, bounds, depth=1)
    assert m1.left() >= m0.right() and h1.left() >= m0.right()  # submenu shifts right for depth=1

    view["practice"]["pointer"]["menu_open"] = False
    overlay.take_view(view)
    assert overlay.layer.boxes == [[100, 850, 60, 24]]  # orange frame restored when menu closes


def test_wrong_menu_dodges_with_short_hop_and_updates_bubble_text(overlay):
    """3: unrelated menu (e.g. Add while step expects Object) changes bubble text, dodges outside the menu with a
    short 0.2s hop, and returns smoothly once the menu closes."""
    from PySide6.QtCore import QPointF, QRectF

    from app.overlay import BUDDY, DODGE_SECONDS, wrong_menu_say

    assert wrong_menu_say("Object") == "이 메뉴가 아니에요, Object를 눌러요"
    assert wrong_menu_say("File") == "이 메뉴가 아니에요, File을 눌러요"

    view = json.loads(json.dumps(VIEW))
    view["practice"]["pointer"] = {
        "box": [160, 850, 60, 24], "say": "크기를 바꿔요", "menu": True,
        "menu_open": False, "menu_wrong": False, "menu_expected": "Object",
    }
    overlay.take_view(view)
    orig_at = overlay.layer.at
    # Open an unrelated menu right where the character was standing
    view["practice"]["pointer"].update(menu_open=True, menu_wrong=True, menu_rows=12, menu_expected="Object")
    overlay.layer.set(
        overlay._last_frame, [], view["practice"]["pointer"], view["host"],
        cursor=QPointF(orig_at[0], orig_at[1]),
    )
    assert overlay.layer._say() == "이 메뉴가 아니에요, Object를 눌러요"
    assert overlay.layer._dodge_at is not None  # 0.2s hop dodge started
    # Advance through the dodge animation
    overlay.layer._dodge_at = time.monotonic() - DODGE_SECONDS * 0.5
    overlay.layer._step()
    assert overlay.layer._dodge_hop > 0  # light upward hop mid-flight
    overlay.layer._dodge_at = time.monotonic() - DODGE_SECONDS - 0.05
    overlay.layer._step()
    assert overlay.layer._dodge_at is None and overlay.layer._dodge_hop == 0.0
    me = QRectF(overlay.layer.at[0], overlay.layer.at[1], BUDDY, BUDDY)
    assert not me.intersects(overlay.layer._wrong_menu_rect)

    # Closing the wrong menu returns smoothly to the original spot without hop
    view["practice"]["pointer"].update(menu_open=False, menu_wrong=False)
    overlay.take_view(view)
    assert overlay.layer._dodge_at is None and overlay.layer._say() == "크기를 바꿔요"


def test_wrong_menu_dims_surfaces_under_actual_wrong_menu_not_expected_button(overlay, monkeypatch):
    """Review regression 4: when menu_wrong=True, occluded_surfaces uses the actual opened wrong_menu_rect (near the
    cursor), not the closed expected header button's rectangle."""
    from PySide6.QtCore import QPoint

    from app.hud import S

    view = json.loads(json.dumps(VIEW))
    # Expected button sits far left (x=10, away from the open card at x=306), while wrong menu opens over the card
    view["practice"]["pointer"] = {
        "box": [10, 850, 50, 24], "say": "Object", "menu": True,
        "menu_open": False, "menu_wrong": False, "menu_expected": "Object",
    }
    overlay.take_view(view)
    overlay.press("menu")
    assert overlay.card.isVisible()
    card_center = overlay.card.geometry().center()
    monkeypatch.setattr("app.overlay.QCursor.pos", staticmethod(lambda: QPoint(card_center.x(), card_center.y())))
    view["practice"]["pointer"].update(menu_open=True, menu_wrong=True, menu_rows=12, menu_expected="Object")
    overlay.take_view(view)
    assert overlay.card in overlay._dimmed
    assert overlay.card.windowOpacity() == pytest.approx(S.MENU_DIM_OPACITY, abs=0.01)


def test_character_avoids_top_right_gizmo_nav_and_bubble_avoids_header(qapp):
    """4 & 5: character avoids 3D viewport top-right axis gizmo/navigation buttons; speech bubble never covers the
    Blender header bar or orange target frame, dropping below when sides collide."""
    from PySide6.QtCore import QRectF

    from app.overlay import BUDDY, header_rect, place_buddy, view3d_reserved_rects

    host = QRectF(0, 28, 1200, 772)
    bounds = QRectF(0, 0, 1400, 850)
    reserved = view3d_reserved_rects(host)
    hdr = header_rect(host, bounds)

    # Target near top-right corner of 3D view (right next to gizmo & nav buttons)
    top_right_target = QRectF(1120, 60, 40, 24)
    got = place_buddy(top_right_target, host, bounds, [], [], (140, 28))
    me = QRectF(got["x"], got["y"], BUDDY, BUDDY)
    talk = QRectF(got["bubble_x"], got["bubble_y"], 140, 28)
    assert all(not me.intersects(r) and not talk.intersects(r) for r in reserved), (me, talk, reserved)

    # Target in Blender header bar: bubble must not cover header bar or target frame
    hdr_target = QRectF(200, 2, 60, 24)
    got_h = place_buddy(hdr_target, host, bounds, [], [], (180, 28))
    talk_h = QRectF(got_h["bubble_x"], got_h["bubble_y"], 180, 28)
    assert not talk_h.intersects(hdr) and not talk_h.intersects(hdr_target), (talk_h, hdr, hdr_target)


def test_chat_hide_button_persists_keeps_ask_box_and_shows_unread_dot(overlay):
    """9: message-off button beside menu hides bubbles/refs while keeping Ask box, shows an orange dot on new answer
    without auto-opening, and persists across restarts in overlay.json."""
    from app import overlay as module

    view = json.loads(json.dumps(VIEW))
    overlay.take_view(view)
    overlay.ask("질문 1")
    overlay.show_answer("답변 1입니다.")
    assert overlay.log.isVisible() and overlay.ask_box.isVisible()
    assert overlay.dialog.chat_toggle.kind == "message-off"

    # Click hide: bubbles hide, Ask box remains visible, persisted in overlay.json
    overlay.dialog.chat_toggle.click()
    assert overlay.chat_hidden is True
    assert not overlay.log.isVisible() and overlay.ask_box.isVisible()
    assert module.load_chat_hidden(overlay.state_path) is True
    assert not overlay.dialog.chat_toggle.dot

    # New answer arrives while hidden: stays hidden, shows orange dot
    overlay.ask("질문 2")
    overlay.show_answer("새 답변입니다.")
    assert overlay.chat_hidden is True and not overlay.log.isVisible()
    assert overlay.dialog.chat_toggle.dot is True

    # Reloaded overlay remembers hidden state
    reloaded = module.Overlay(Box(), lambda _q: None, lambda: None, state_path=overlay.state_path,
                              ime_check=lambda: False)
    reloaded.timer.stop()
    try:
        assert reloaded.chat_hidden is True
    finally:
        reloaded.hide_all()

    # Click again: shows conversation and clears dot
    overlay.dialog.chat_toggle.click()
    assert overlay.chat_hidden is False and overlay.log.isVisible()
    assert overlay.dialog.chat_toggle.dot is False
    assert module.load_chat_hidden(overlay.state_path) is False


def test_waiting_answer_shows_progress_stage_and_elapsed_seconds(overlay):
    """10: while waiting for an answer, show stage + elapsed seconds instead of bare '…', connected from window.stage."""
    from app import __main__ as main

    view = json.loads(json.dumps(VIEW))
    overlay.take_view(view)
    overlay.ask("모디파이어가 안 보여요")
    waiting = overlay.log.visible_text()
    assert "…" in waiting and "초)" in waiting and waiting.strip() != "…"

    # Stage update from app/window.py replaces the waiting text in the answer bubble
    overlay.show_stage("설명서 찾는 중 → 답 쓰는 중… (2초)")
    assert "설명서 찾는 중 → 답 쓰는 중… (2초)" in overlay.log.visible_text()

    # Wire check through connect_overlay
    from PySide6.QtCore import QObject, Signal

    class FakeBridge(QObject):
        view_received = Signal(object)
        stage_changed = Signal(object, str)
        piece = Signal(object, str)
        finished = Signal(object)
        failed = Signal(object, str)

    class FakeWin:
        def __init__(self):
            self.bridge = FakeBridge()
            self.icon = QtWidgets.QWidget()
            self.blender_pid = None

        def isVisible(self):
            return False

    w = FakeWin()
    main.connect_overlay(w, overlay)
    overlay.corner_timer.stop()
    turn = type("T", (), {"from_overlay": True, "answer": "완료 답입니다."})()
    w.bridge.stage_changed.emit(turn, "작업 상태 읽음 → 설명서 찾는 중… (3초)")
    assert "작업 상태 읽음 → 설명서 찾는 중… (3초)" in overlay.log.visible_text()
    w.bridge.finished.emit(turn)
    assert "완료 답입니다." in overlay.log.visible_text() and not overlay.log.waiting


def test_ask_korean_ime_composition_enter_does_not_drop_last_char(qapp):
    """11: pressing Enter during macOS Korean IME composition commits the preedit text before sending so the last
    syllable is never dropped."""
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QInputMethodEvent, QKeyEvent

    from app.overlay import Ask

    sent = []
    ask = Ask(sent.append)
    ask.edit.setText("안")
    # Simulate active Korean IME preedit ("녕")
    ask.edit.inputMethodEvent(QInputMethodEvent("녕", []))
    assert ask.edit._composing is True

    # Press Enter while composing: must NOT immediately send partial "안"
    ask.edit.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Return, Qt.NoModifier))
    assert sent == []

    # IME commits "녕" and clears preedit -> full "안녕" is sent once
    commit_ev = QInputMethodEvent("", [])
    commit_ev.setCommitString("녕")
    ask.edit.inputMethodEvent(commit_ev)
    qapp_process()
    assert sent == ["안녕"] and ask.edit.text() == ""

    # Fallback path when OS inputMethod().commit() emits no event: preedit is still preserved
    sent.clear()
    ask.edit.setText("한")
    ask.edit.inputMethodEvent(QInputMethodEvent("글", []))
    ask.edit.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Return, Qt.NoModifier))
    qapp_process()
    assert sent == ["한글"] and ask.edit.text() == ""


def test_manual_step_hint_ime_korean_hint_and_assign_check_note(overlay):
    """14, 15, 16: manual step shows '다 되면 [>]를 눌러 주세요', Korean IME shows switch notice on shortcut steps
    (and hides on English), and asking state displays Assign check_note."""
    from app.hud import S

    # 14: manual step without scene detection
    view = json.loads(json.dumps(VIEW))
    view["practice"]["manual"] = True
    overlay.take_view(view)
    assert overlay.dialog.manual_hint.isVisible() and overlay.dialog.manual_hint.text() == S.MANUAL_NEXT_HINT
    view["practice"]["manual"] = False
    overlay.take_view(view)
    assert not overlay.dialog.manual_hint.isVisible()

    # 15: Korean IME on shortcut step -> shows hint; switch to English -> clears hint (including while hidden/folded)
    ko = [True]
    overlay._ime_check = lambda: ko[0]
    overlay.take_view(view)  # key="S"
    assert overlay.dialog.ime_hint.isVisible() and overlay.dialog.ime_hint.text() == S.IME_KOREAN_HINT
    # Hide dialog (e.g. folded or app switch), switch to English, then re-show: hint must be hidden, not stale
    overlay.dialog.hide()
    ko[0] = False
    overlay.place()
    assert overlay.dialog.isVisible() and not overlay.dialog.ime_hint.isVisible()

    # 16: Assign check_note shown under '됐나요?'
    view["practice"]["asking"] = True
    view["practice"]["check_note"] = "선택 주황색 때문에 색이 안 보이면 Tab으로 Object Mode로 나가서 확인하세요."
    overlay.take_view(view)
    assert "선택 주황색 때문에 색이 안 보이면" in overlay.dialog.body.text()


def test_learning_direction_answer_attaches_start_course_button(overlay):
    """Mac fix 7: learning-direction question appends a curriculum recommendation and [이 과정 시작] button that starts
    the recommended course in Blender without any extra API call."""
    from app.hud import S

    view = json.loads(json.dumps(VIEW))
    view["curriculum"] = {"base": [0, 12], "locked": True, "goal": "basic"}
    overlay.take_view(view)
    overlay.ask("뭐부터 하면 좋을까요?")
    overlay.show_answer("처음이라면 화면 조작부터 익히는 게 좋아요.\n\n근거: 없음", final=True)

    assert len(overlay.log.start_buttons) == 1
    btn = overlay.log.start_buttons[0]
    assert btn.text() == S.START_RECOMMENDED
    assert "추천 과정" in overlay.log.visible_text() and "F00" not in overlay.log.visible_text()
    # Button must render opaque BRAND orange fill (never translucent from container stylesheet) with white text/icon
    img = btn.grab().toImage()
    px = img.pixelColor(img.width() - 4, img.height() // 2)
    assert px.alpha() == 255 and px.red() >= 240 and 150 <= px.green() <= 180 and px.blue() <= 80, px
    assert btn.fg_color == S.CAP_TEXT
    btn.click()
    assert any(cmd.get("do") == "start" and cmd.get("course") == "sword" for cmd in overlay.mailbox.sent)


def test_app_quits_using_parent_pid_and_window_accepts_close(qapp, overlay, monkeypatch):
    """Mac fix 4: helper app exits when parent Blender PID dies even before any view arrives, and Window.closeEvent
    accepts closure during shutdown."""
    from PySide6.QtGui import QCloseEvent

    from app import __main__ as main
    from app import screen
    from app.window import Window

    win = Window(lambda: None, overlay.state_path.with_name("log.jsonl"))
    quits = []
    monkeypatch.setattr(QtWidgets.QApplication, "quit", lambda: quits.append(1))
    monkeypatch.setattr(screen, "alive", lambda pid, platform=None: False)
    main.connect_overlay(win, overlay, parent_pid=999999)
    overlay.corner_timer.stop()
    # Even with overlay.view == None, dead parent_pid triggers shutdown
    overlay.corner_timer.timeout.emit()
    assert quits == [1] and win._quitting is True
    ev = QCloseEvent()
    win.closeEvent(ev)
    assert ev.isAccepted()
    win.icon.hide()
    win.hide()


