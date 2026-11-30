"""바깥 그리기(11-30 사용자: "블렌더 안에 있는건 죄다 빼라 … 다 밖에서 블렌더 위에 그리는거"):
도우미 앱(app/overlay.py)이 Blender 창 위에 대화창·질문 칸·누를 곳 네모·캐릭터·접힌 동그라미·커리큘럼을 그린다.
애드온은 옛 구조처럼 상태만 읽어 보내고(POST /view, 바뀔 때만 + 2초마다 살아 있다는 표시) 앱의 버튼 명령(GET /command)을 돌린다.

앱이 3초 넘게 답하지 않으면(꺼짐·아직 켜지는 중) active()가 False가 되어 Blender 안 화면(practice.py)이 저절로 다시 그려진다.
환경 설정 > 애드온 > 도우미의 '바깥 앱에 그리기'를 끄면 늘 Blender 안 화면이다(Mac 확인 전 안전망).
"""

from __future__ import annotations

import json
import os
import queue
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import bpy

from . import curriculum, point3d, practice, spotlight

CONFIG = Path(__file__).resolve().parent / "config.json"
TOKEN_HEADER = "X-Tutor-Token"  # same as app/receiver.py
INTERVAL = 0.2
FAST = 0.02            # 앱이 그리는 동안 명령을 보는 간격(누름이 화면에 닿는 시간)
ALIVE_SECONDS = 3.0   # 마지막으로 앱이 받은 뒤 이만큼 지나면 Blender 안 화면으로 돌아간다
HEARTBEAT = 2.0       # 바뀐 것이 없어도 이만큼마다 보낸다(앱이 Blender가 살아 있는지 안다)
LAUNCH_AGAIN = 60.0   # 앱을 켠 뒤 이만큼은 다시 켜지 않는다
COMMAND_TIMEOUT = 25.0  # longer than app/receiver.py WAIT

_link = {"cv": threading.Condition(), "outbox": None, "sent_key": None, "sent_at": 0.0, "ok_at": -1e9,
         "launched_at": -1e9, "full_at": -1e9, "threads": [], "commands": queue.Queue()}


# --- 켜짐 ---------------------------------------------------------------------------------------

def wanted() -> bool:
    try:
        return bool(bpy.context.preferences.addons[__package__].preferences.outside)
    except (KeyError, AttributeError):
        return False


SHEET_ENV = "BLENDER_TUTOR_SHEET"  # scripts/pointer_sheet.py: act as if the app draws (clean captures), never launch it


def active() -> bool:
    """지금 바깥 앱이 그리는 중인가(앱이 최근에 받았을 때만)."""
    if os.environ.get(SHEET_ENV):
        return True
    return wanted() and time.monotonic() - _link["ok_at"] < ALIVE_SECONDS


def _config() -> dict | None:
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _request(config: dict, path: str, body: dict | None = None, timeout: float = 2.0) -> dict:
    data = None if body is None else json.dumps(body, ensure_ascii=False, default=str).encode("utf-8")
    request = urllib.request.Request(f"http://127.0.0.1:{config['port']}{path}", data=data,
                                     headers={"Content-Type": "application/json; charset=utf-8", TOKEN_HEADER: config["token"]})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read())


def _send_loop() -> None:
    """Thread: send the newest view. Failure (app not up) waits a second and tries the newest again.
    config.json is read on every try: a reinstall gives a new port and token (outside_check.py caught a stale one)."""
    cv = _link["cv"]
    while True:
        with cv:
            cv.wait_for(lambda: _link["outbox"] is not None)
            key, view = _link["outbox"]
            _link["outbox"] = None
        try:
            _request(_config() or {}, "/view", view)
            _link["ok_at"], _link["sent_key"] = time.monotonic(), key
        except (OSError, ValueError, KeyError):
            _link["sent_key"] = None
            time.sleep(1.0)


def _command_loop() -> None:
    """Thread: wait for the app's button presses; when the app is away, look again every second."""
    seq = 0
    while True:
        try:
            got = _request(_config() or {}, f"/command?after={seq}", timeout=COMMAND_TIMEOUT)
        except (OSError, ValueError, KeyError):
            time.sleep(1.0)
            continue
        if got.get("seq", 0) < seq:  # the app started again: its numbers start from 0
            seq = 0
            continue
        for command in got.get("commands", []):
            _link["commands"].put(command)
        seq = got.get("seq", seq)


def _ensure_threads() -> None:
    if any(t.is_alive() for t in _link["threads"]):
        return
    _link["threads"] = [threading.Thread(target=fn, daemon=True) for fn in (_send_loop, _command_loop)]
    for t in _link["threads"]:
        t.start()


def push(view: dict) -> None:
    """Hand the view to the sending thread (main thread, cheap). Unchanged views go only every HEARTBEAT."""
    key = json.dumps(view, sort_keys=True, ensure_ascii=False, default=str)
    now = time.monotonic()
    if key == _link["sent_key"] and now - _link["sent_at"] < HEARTBEAT:
        return
    _link["sent_at"] = now
    with _link["cv"]:
        _link["outbox"] = (key, view)
        _link["cv"].notify()


# --- 보낼 것 --------------------------------------------------------------------------------------

def _main_window():
    windows = bpy.context.window_manager.windows
    return windows[0] if windows else None


def _rect(x, y, w, h) -> list[int]:
    return [int(x), int(y), int(w), int(h)]


def host_rect(window) -> list[int] | None:
    """대화창을 띄울 화면(practice.host_area)의 비어 있는 그리는 곳: 창 픽셀, 왼쪽 아래 원점."""
    area = practice.host_area(window.screen)
    if area is None:
        return None
    region = next((r for r in area.regions if r.type == "WINDOW"), None)
    if region is None:
        return None
    left, right, bottom = practice._overlap(area, bpy.context.preferences)
    return _rect(region.x + left, region.y + bottom, region.width - left - right, region.height - bottom)


def highlights() -> list[list[int]]:
    """누를 곳 네모들(창 픽셀). 팝업 메뉴가 열려 있으면 이전 주황 테두리는 즉시 숨긴다(메뉴 안 파란 강조만 남김)."""
    if spotlight.menu_status():
        return []
    boxes = [_rect(*b) for b in _found()]
    want = practice._point["want"]
    if want and want[0] == "tab":
        box = practice.tab_box(practice._properties(bpy.context), want[1])
        if box:
            boxes.append(_rect(*box))
    return boxes


def _menu_fields(menu: dict | None, expected_fallback: str = "") -> dict:
    if not menu or not menu.get("open"):
        return {
            "menu_open": False, "menu_wrong": False, "menu_row": None,
            "menu_rows": 0, "menu_depth": 0, "menu_expected": expected_fallback,
            "menu_next_label": "", "menu_name": "",
        }
    return {
        "menu_open": True,
        "menu_wrong": bool(menu.get("wrong", False)),
        "menu_row": menu.get("row"),
        "menu_rows": int(menu.get("rows", 0)),
        "menu_depth": int(menu.get("depth", 0)),
        "menu_expected": menu.get("expected") or expected_fallback,
        "menu_next_label": menu.get("next_label", ""),
        "menu_name": menu.get("menu", ""),
    }


def _pointer_dict(op: dict | None, anchor) -> dict | None:
    """Build pointer dict for the overlay: spotlight UI target (+ open menu info) first, else 3D viewport target."""
    sel_mode = practice._current_select_mode(bpy.context)
    point = practice.point_for(op, sel_mode)
    is_menu = bool(point and "menu" in point[1])
    expected = (point[1].get("menu_path") or [""])[0] if is_menu else ""
    menu = spotlight.menu_status()
    if anchor is not None:
        return {
            "box": _rect(*anchor[:4]),
            "say": anchor[4] or (op or {}).get("why") or practice.S.POINT_SAY,
            "menu": is_menu,
            **_menu_fields(menu, expected),
        }
    auto = auto_pointer(op, menu=menu)
    if auto is not None:
        return auto
    ptr3d = point3d.pointer_for(bpy.context, op, practice.S.POINT_SAY)
    if ptr3d is not None and menu and menu.get("open"):
        ptr3d = {**ptr3d, **_menu_fields(menu, expected)}
    return ptr3d


def practice_view() -> dict | None:
    p = practice._progress
    if p is None:
        return None
    view = practice.dialog_view()
    view["buttons"] = [(label, action) for label, action in view["buttons"] if action != "detail"]
    anchor = practice._pointer_anchor(bpy.context)
    op = p.operation if not p.asking else None
    keys = (op or {}).get("keys") or ""
    check_note = practice.shown_text(p.step["check_note"]) if p.step.get("check_note") else ""
    manual = bool(not p.asking and not p.complete and (op is None or not op.get("detect")))
    return {
        **view, "course": p.course["id"], "course_name": p.course["name"], "index": p.index,
        "asking": p.asking, "complete": p.complete, "already_met": bool(p.already_met),
        "revisit_state": p.revisit_state, "manual": manual, "check_note": check_note,
        "unseen": practice._ui["unseen"],
        "name_shown": practice.S.CONFIRM.format(name=view["name"]) if p.asking else view["name"],
        "detail": practice.detail_sections(unfold=True),
        "key": practice._key_token(), "mouse": bool(re.search("[가-힣]", keys)) and keys != "없음",
        "result": p.course.get("result", ""),
        "steps": [{"name": s["name"], "section": s["section"], "done": s["label"] in p.finished} for s in p.steps],
        "pointer": _pointer_dict(op, anchor),
    }


def _found() -> list:
    """spotlight가 찾은 네모들. 점·선·면 고르기 단계는 찾은 모드 드롭다운 대신 그 오른쪽 버튼(practice.select_box)."""
    boxes = list(spotlight.found().values())
    which = spotlight.status().get("target", {}) or {}
    if "select" in which:
        boxes = [practice.select_box(b, which["select"], spotlight._widget_height()) for b in boxes]
    return boxes


def auto_pointer(op: dict | None, menu: dict | None = None) -> dict | None:
    """Every step with an orange frame: the character goes beside it and says the step's why (11-30 user: "가리켜서
    보여 줄 필요가 있을 때 … 모든 과정에 있으면 더 좋고"). The frames come from spotlight, so no step needs its own."""
    boxes = _found()
    if not boxes or not op:
        return None
    sel_mode = practice._current_select_mode(bpy.context)
    point = practice.point_for(op, sel_mode)
    is_menu = bool(point and "menu" in point[1])
    expected = (point[1].get("menu_path") or [""])[0] if is_menu else ""
    if menu is None:
        menu = spotlight.menu_status()
    return {"box": _rect(*boxes[0]), "say": op.get("why") or practice.S.POINT_SAY,
            "menu": is_menu, **_menu_fields(menu, expected)}


def window_pixels(window) -> tuple[float, float]:
    """The window's size in the pixels that areas and regions use. On a Retina Mac, window.width/height are in points
    while areas are in pixels (11-30 Mac screenshot: the dialog sat twice as far right and ran off the screen), so the
    size is scaled by the areas' own extent. Elsewhere the scale is 1."""
    right = max((a.x + a.width for a in window.screen.areas), default=0)
    scale = right / window.width if window.width and right > window.width * 1.2 else 1.0
    return window.width * scale, window.height * scale


def view() -> dict | None:
    window = _main_window()
    if window is None:
        return None
    prefs = bpy.context.preferences.system
    w, h = window_pixels(window)
    return {
        "window": {"x": window.x, "y": window.y, "w": w, "h": h, "pid": os.getpid(),
                   "scale": prefs.ui_scale, "pixel": prefs.pixel_size, "platform": sys.platform},
        "host": host_rect(window),
        "highlights": highlights(),
        "practice": practice_view(),
        "courses": [{"id": cid, "name": c["name"], "summary": c.get("summary", ""), "stage": c.get("stage") or "",
                     "level": c.get("level", "")} for cid, c in practice.courses().items()],
        "curriculum": curriculum.view(),
        "file": os.path.basename(bpy.data.filepath),
    }


# --- 앱의 명령 ------------------------------------------------------------------------------------

def _override():
    """대신 해 주기처럼 3D 화면에서 돈 것처럼 돌린다."""
    found = practice._main_view(bpy.context)
    if found is None:
        window = _main_window()
        return {"window": window} if window else {}
    window, area, region = found
    return {"window": window, "area": area, "region": region}


def run(command: dict) -> str | None:
    """Run one command from the app on the main thread. Returns a problem text or None."""
    context = bpy.context
    do = command.get("do")
    p = practice._progress
    if do == "press":
        action = str(command.get("action", ""))
        if action in ("next", "back", "yes", "no") and p is not None:
            p.on_state(practice.snapshot(context))  # 누른 순간의 상태를 기준으로
        if action == "do_for_me":
            return practice.do_for_me(context)
        practice.press(action)
        if p is not None and p.revisiting:
            p.on_state(practice.snapshot(context))  # 뒤로·앞으로 오갈 때 '이미 됐어요 ✓'를 즉시 계산
        practice.save(context)
        curriculum.sync_pick_to_practice()
        practice.redraw(context)
        return None
    with context.temp_override(**_override()):
        if do == "goto" and p is not None:
            bpy.ops.tutor.practice_move(action="goto", index=int(command["index"]))
            curriculum.sync_pick_to_practice()
        elif do == "start":
            bpy.ops.tutor.practice_start(course=str(command["course"]), step=str(command.get("step", "")))
            curriculum.sync_pick_to_practice()
        elif do == "stop":
            bpy.ops.tutor.practice_stop()
        elif do == "video_open":
            bpy.ops.tutor.video_open(n=int(command["n"]))
        elif do == "video_course":
            bpy.ops.tutor.practice_from_video(url=str(command["url"]), title=str(command.get("title", "")),
                                              transcript=str(command["transcript"]))
        elif do == "goal":
            bpy.ops.tutor.curriculum_goal(goal=str(command["goal"]))
        elif do == "unlock":
            bpy.ops.tutor.curriculum_unlock()
        elif do == "pick":
            bpy.ops.tutor.curriculum_pick(unit=str(command["unit"]))
        elif do == "unit_done":
            bpy.ops.tutor.curriculum_done("EXEC_DEFAULT", unit=str(command["unit"]))
        elif do == "review":
            bpy.ops.tutor.curriculum_review(unit=str(command["unit"]))
        elif do == "learner":
            bpy.ops.tutor.curriculum_learner("EXEC_DEFAULT", name=str(command["name"]))
        elif do == "export":
            bpy.ops.tutor.curriculum_export()
        elif do == "state":  # 질문 칸에서 물을 때: 지금 작업 상태를 앱에 보낸다(창을 부르지 않음)
            package = __import__(__package__, fromlist=["work_state"])
            state = package.work_state(context)
            state["_quiet"] = True
            config = _config()
            if config:
                threading.Thread(target=_post_quiet, args=(config, state), daemon=True).start()
        else:
            return f"모르는 명령이에요: {do!r}"
    return None


def _post_quiet(config: dict, state: dict) -> None:
    try:
        _request(config, "/state", state, timeout=3.0)
    except OSError as error:
        print(f"[도우미] 작업 상태를 도우미 앱에 보내지 못했어요: {error}")


def _take_commands() -> int:
    ran = 0
    while not _link["commands"].empty():
        ran += 1
        command = _link["commands"].get_nowait()
        try:
            problem = run(command)
        except (RuntimeError, KeyError, TypeError, ValueError) as error:  # a refused poll, a bad value from the app
            problem = f"{type(error).__name__}: {error}"
        if problem:
            print(f"[도우미] {problem}")
    return ran


def _launch(config: dict) -> None:
    if os.environ.get(SHEET_ENV):
        return
    if time.monotonic() - _link["launched_at"] < LAUNCH_AGAIN:
        return
    _link["launched_at"] = time.monotonic()
    package = __import__(__package__, fromlist=["launch_app"])
    package.launch_app(config)


def tick():
    """Every FAST seconds while the app draws: run its commands and send the new view at once (a press shows in
    tens of milliseconds, not on the next INTERVAL; outside_check.py measured 205 ms before). The full round (config file,
    threads, launching the app, the periodic view) stays every INTERVAL. Building a view takes about 2 ms (same check)."""
    on = wanted()
    now = time.monotonic()
    if on and _take_commands():
        current = view()
        if current is not None:
            push(current)
    if on and now - _link["full_at"] >= INTERVAL:
        _link["full_at"] = now
        config = _config()
        if config is not None:
            _ensure_threads()
            if not active():
                _launch(config)
            current = view()
            if current is not None:
                push(current)
    shown = active()
    if shown != practice.OUTSIDE["on"]:
        practice.OUTSIDE["on"] = shown
        spotlight.DRAW["frame"] = not shown
        if shown:
            practice._ui["buttons"] = []  # no inside button places while the app draws (the next inside draw refills them)
        practice.redraw(bpy.context)
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                area.tag_redraw()
    return FAST if shown else INTERVAL


class TUTOR_OT_dump_view(bpy.types.Operator):
    """Write what the app would get now (view()) to a file: scripts/pointer_sheet.py renders the overlay from it."""
    bl_idname = "tutor.dump_view"
    bl_label = "도우미 화면 정보 저장"
    bl_options = {"INTERNAL"}

    filepath: bpy.props.StringProperty()

    def execute(self, context):
        Path(self.filepath).write_text(json.dumps(view(), ensure_ascii=False), encoding="utf-8")
        return {"FINISHED"}


class TUTOR_AP_prefs(bpy.types.AddonPreferences):
    bl_idname = __package__

    outside: bpy.props.BoolProperty(
        name="바깥 도우미 앱에 그리기", default=True,
        description="대화창·질문 칸·누를 곳 표시·커리큘럼을 도우미 앱이 Blender 위에 그려요. 끄면 Blender 안에 그려요")

    def draw(self, context):
        self.layout.prop(self, "outside")
        self.layout.label(text="도우미 앱이 꺼져 있으면 저절로 Blender 안에 그려요.")


def register():
    bpy.utils.register_class(TUTOR_AP_prefs)
    bpy.utils.register_class(TUTOR_OT_dump_view)
    bpy.app.timers.register(tick, first_interval=1.0, persistent=True)


def unregister():
    if bpy.app.timers.is_registered(tick):
        bpy.app.timers.unregister(tick)
    practice.OUTSIDE["on"] = False
    spotlight.DRAW["frame"] = True
    bpy.utils.unregister_class(TUTOR_OT_dump_view)
    bpy.utils.unregister_class(TUTOR_AP_prefs)
