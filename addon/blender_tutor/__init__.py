"""Blender 첫걸음 도우미 add-on: F10 sends the current work state to the helper app and brings its window up.
After the first F10 a thread waits for screen targets from the helper window ([… 위치 보기] under an answer)
and spotlight.py frames that place for SHOW_SECONDS. The practice courses (따라 하기) live in practice.py / course.py.

The state is describe.describe() (a byte-identical copy of bench/blender/describe.py) plus a few extra fields.
config.json next to this file is written by `python -m app.install`: {"port", "token", "command", "cwd"}.
"""

import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import bpy

from . import curriculum, outside, practice, spotlight
from .describe import describe
from .practice import glTF2_post_export_callback  # noqa: F401  (Blender의 glTF 내보내기가 켜진 애드온에서 이 이름을 찾음)

CONFIG = Path(__file__).resolve().parent / "config.json"
TOKEN_HEADER = "X-Tutor-Token"  # same as app/receiver.py
RECENT_OPS = 5
LAUNCH_WAIT = 30.0  # seconds to wait for a freshly started helper app to answer
APP_LOG = Path(tempfile.gettempdir()) / "blender_tutor_app.log"
TARGET_TIMEOUT = 25.0  # longer than the app's WAIT (app/receiver.py), which answers within 20 s
SHOW_SECONDS = 10.0  # how long a target from the helper window stays framed
FOUND_AFTER = 1.2  # spotlight has located the target by then (three redraws of 0.15 s, plus slack)
TAKE_EVERY = 0.25

_keymaps = []
_targets: queue.Queue = queue.Queue()  # (seq, target) from the watching thread to Blender's main thread
_watch = {"thread": None, "shown": 0}  # shown: seq of the target spotlight shows for the helper window


def op_name(bl_idname: str) -> str:
    """OBJECT_OT_join -> object.join"""
    prefix, sep, rest = bl_idname.partition("_OT_")
    return f"{prefix.lower()}.{rest}" if sep else bl_idname


def work_state(context) -> dict:
    state = describe()
    state["language"] = context.preferences.view.language
    state["blender_version"] = bpy.app.version_string
    state["recent_ops"] = [op_name(op.bl_idname) for op in context.window_manager.operators][-RECENT_OPS:]
    state["file"] = os.path.basename(bpy.data.filepath)
    state["_pid"] = os.getpid()  # the app quits when this Blender closes (app/__main__.py); the app takes it off
    if practice.state() is not None:  # 따라 하기 중이면 지금 단계·조작
        state["practice"] = {k: v for k, v in practice.state().items() if k not in ("events", "finished")}
    return state


def post_state(config: dict, state: dict, timeout: float = 2.0) -> None:
    """POST the state to the helper app. Raises OSError when nobody listens, HTTPError when it refuses."""
    request = urllib.request.Request(
        f"http://127.0.0.1:{config['port']}/state",
        data=json.dumps(state, ensure_ascii=False, default=str).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8", TOKEN_HEADER: config["token"]},
    )
    urllib.request.urlopen(request, timeout=timeout).read()


def launch_app(config: dict) -> None:
    """Start the helper app detached from Blender (it watches BLENDER_TUTOR_PARENT_PID and exits once Blender closes)."""
    if sys.platform == "win32":
        detach = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
    else:
        detach = {"start_new_session": True}
    env = {**os.environ, "PYTHONUTF8": "1", "BLENDER_TUTOR_PARENT_PID": str(os.getpid())}
    with open(APP_LOG, "a", encoding="utf-8") as log:
        subprocess.Popen(config["command"], cwd=config["cwd"], env=env,
                         stdin=subprocess.DEVNULL, stdout=log, stderr=log, **detach)


def send_after_launch(config: dict, state: dict) -> None:
    """Runs in a thread: keep trying until the new app's receiver is up."""
    deadline = time.monotonic() + LAUNCH_WAIT
    while time.monotonic() < deadline:
        time.sleep(0.5)
        try:
            post_state(config, state)
            watch_targets(config)
            return
        except urllib.error.HTTPError as error:
            print(f"[도우미] 도우미 창이 작업 상태를 받지 않았어요({error.code}).")
            return
        except OSError:
            continue
    print(f"[도우미] 도우미 창이 켜지지 않았어요. 기록: {APP_LOG}")


# --- screen targets from the helper window -------------------------------------------------

def _request(config: dict, path: str, body: dict | None = None, timeout: float = 2.0) -> dict:
    request = urllib.request.Request(
        f"http://127.0.0.1:{config['port']}{path}",
        data=None if body is None else json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", TOKEN_HEADER: config["token"]},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read())


def _watch_loop(config: dict) -> None:
    """Thread: wait for the next target until the helper app goes away (it is started again by F10)."""
    seq = 0
    while True:
        try:
            got = _request(config, f"/target?after={seq}", timeout=TARGET_TIMEOUT)
        except OSError as error:  # app closed (HTTPError is an OSError too: a refused token, an old app)
            print(f"[도우미] 도우미 창의 화면 안내를 그만 기다려요: {error}")
            return
        if got["target"] is not None and got["seq"] > seq:
            _targets.put((got["seq"], got["target"]))
        seq = got["seq"]


def watch_targets(config: dict) -> None:
    """Start the watching thread unless it runs already. Safe to call from any thread."""
    thread = _watch["thread"]
    if thread is None or not thread.is_alive():
        _watch["thread"] = threading.Thread(target=_watch_loop, args=(config,), daemon=True)
        _watch["thread"].start()


def _report_found(seq: int) -> None:
    found = bool(spotlight.found())
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    threading.Thread(target=_post_found, args=(config, seq, found), daemon=True).start()


def _post_found(config: dict, seq: int, found: bool) -> None:
    try:
        _request(config, "/pointed", {"seq": seq, "found": found})
    except OSError as error:
        print(f"[도우미] 찾았는지 도우미 창에 알리지 못했어요: {error}")


def _end_target(seq: int) -> None:
    if _watch["shown"] == seq:  # not replaced by a newer target meanwhile
        _watch["shown"] = 0
        spotlight.hide()
        practice.release_pointing()


def take_targets():
    """Timer on the main thread: show the newest waiting target."""
    item = None
    while not _targets.empty():
        item = _targets.get_nowait()
    if item:
        seq, target = item
        _watch["shown"] = seq
        spotlight.show(target)
        bpy.app.timers.register(lambda: _report_found(seq), first_interval=FOUND_AFTER)
        bpy.app.timers.register(lambda: _end_target(seq), first_interval=SHOW_SECONDS)
    return TAKE_EVERY


class TUTOR_OT_ask(bpy.types.Operator):
    """지금 작업 상태를 도우미 창에 보내고 창을 부른다"""

    bl_idname = "tutor.ask"
    bl_label = "도우미에게 묻기"

    def execute(self, context):
        if not CONFIG.exists():
            self.report({"ERROR"}, "도우미 설치가 끝나지 않았어요(config.json 없음). 설치 명령을 실행해 주세요.")
            return {"CANCELLED"}
        config = json.loads(CONFIG.read_text(encoding="utf-8"))
        state = work_state(context)
        if sys.platform == "win32":  # let the helper window take the foreground (Windows blocks it otherwise)
            import ctypes
            ctypes.windll.user32.AllowSetForegroundWindow(-1)  # ASFW_ANY
        try:
            post_state(config, state)
            watch_targets(config)
        except urllib.error.HTTPError as error:
            self.report({"ERROR"}, f"도우미 창이 작업 상태를 받지 않았어요({error.code}). 설치를 다시 해 주세요.")
            return {"CANCELLED"}
        except OSError:  # app not running
            launch_app(config)
            threading.Thread(target=send_after_launch, args=(config, state), daemon=True).start()
            self.report({"INFO"}, "도우미 창을 켜는 중이에요…")
        return {"FINISHED"}


def register():
    bpy.utils.register_class(TUTOR_OT_ask)
    practice.register()
    curriculum.register()
    outside.register()
    bpy.app.timers.register(take_targets, first_interval=TAKE_EVERY, persistent=True)
    keyconfig = bpy.context.window_manager.keyconfigs.addon
    if keyconfig:  # None in background mode
        keymap = keyconfig.keymaps.new(name="Window", space_type="EMPTY")
        _keymaps.append((keymap, keymap.keymap_items.new(TUTOR_OT_ask.bl_idname, "F10", "PRESS")))


def unregister():
    for keymap, item in _keymaps:
        keymap.keymap_items.remove(item)
    _keymaps.clear()
    if bpy.app.timers.is_registered(take_targets):
        bpy.app.timers.unregister(take_targets)
    outside.unregister()
    curriculum.unregister()
    practice.unregister()
    bpy.utils.unregister_class(TUTOR_OT_ask)
