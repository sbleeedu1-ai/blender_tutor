"""Screen places named in an answer (app/targets.py) and the way they travel to the add-on (app/receiver.py)."""

import json
import threading
import time
import urllib.request

from app.receiver import TOKEN_HEADER, Pointer, start_receiver
from app.targets import MAX_TARGETS, targets
from tests.test_app import free_port


def labels(answer):
    return [t["label"] for t in targets(answer)]


def test_menu_path_points_at_its_header_menu():
    got = targets("2. 머리줄 `Object > Apply > Rotation`을 누른다.")
    assert got == [{"label": "Object 메뉴", "target": {"menu": ["VIEW3D_MT_object"]}}]
    assert labels("`에지 > 세분`을 눌러요") == ["에지 메뉴"]  # Korean screen names
    assert labels("`File › Export › glTF 2.0`") == ["File 메뉴"]


def test_key_menus_and_plain_words_are_not_targets():
    assert labels("`Shift + A` > `Mesh > UV Sphere`를 눌러요") == []  # the menu of a key, nothing to point at
    assert labels("`Ctrl + A` > `Scale`을 고릅니다.") == []  # a menu item, not the Scale field
    assert labels("`Tab`을 누르세요. Object 모드로 돌아가요.") == []
    assert labels("`Foo > Bar`") == []


def test_fields_named_as_places_to_type():
    assert labels("Location의 Z 칸에 `-1.26`을 입력") == ["Location 칸"]
    assert labels("`Scale` 값을 1로") == ["Scale 칸"]
    assert labels("위치 칸을 0으로") == ["위치 칸"]
    assert labels("Rotation을 지웠어요") == []  # named, but not as a place to type


def test_menus_first_no_repeats_at_most_three():
    answer = ("Rotation X 칸이 90°예요. `Object > Apply > Rotation`, 다시 `Object > Join`, "
              "`File > Export`, `Edit > Undo`, `View > Frame Selected`")
    got = labels(answer)
    assert got[:3] == ["Object 메뉴", "File 메뉴", "Edit 메뉴"] and len(got) == MAX_TARGETS


def test_pointer_wait_returns_newer_target_or_none():
    p = Pointer()
    assert p.wait(0, timeout=0.05) == {"seq": 0, "target": None}
    threading.Timer(0.1, p.point, args=({"menu": ["VIEW3D_MT_add"]},)).start()
    start = time.monotonic()
    assert p.wait(0, timeout=5) == {"seq": 1, "target": {"menu": ["VIEW3D_MT_add"]}}
    assert time.monotonic() - start < 2
    assert p.wait(1, timeout=0.05) == {"seq": 1, "target": None}


def call(port, path, body=None, token="secret"):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}",
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={TOKEN_HEADER: token})
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.status, json.loads(r.read())


def test_receiver_hands_target_and_takes_found_while_state_still_works():
    pointer, pointed, states = Pointer(), [], []
    port = free_port()
    server = start_receiver(port, "secret", states.append, pointer, lambda seq, found: pointed.append((seq, found)))
    try:
        waiting = {}
        thread = threading.Thread(target=lambda: waiting.update(got=call(port, "/target?after=0")))
        thread.start()
        time.sleep(0.2)
        assert call(port, "/state", {"file": "a.blend"}) == (200, {"ok": True})  # not blocked by the wait
        pointer.point({"prop": "location", "rna": "Object"})
        thread.join(5)
        assert waiting["got"] == (200, {"seq": 1, "target": {"prop": "location", "rna": "Object"}})
        assert call(port, "/pointed", {"seq": 1, "found": True})[0] == 200
        assert pointed == [(1, True)] and states == [{"file": "a.blend"}]
        for path, body, token in (("/target?after=x", None, "secret"), ("/target", None, "wrong"),
                                  ("/pointed", {"seq": "1", "found": True}, "secret")):
            try:
                call(port, path, body, token)
                raise AssertionError(path)
            except urllib.error.HTTPError as error:
                assert error.code in (400, 403)
    finally:
        server.shutdown()
        server.server_close()
