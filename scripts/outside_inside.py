"""outside_check.py가 Blender 안에서 돌리는 쪽(직접 부르지 않는다)."""

import importlib
import json
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path

import bpy

OUT = Path(sys.argv[sys.argv.index("--") + 1])
sys.path.insert(0, sys.argv[sys.argv.index("--") + 2])
from app.receiver import Mailbox, start_receiver  # noqa: E402

pkg = "bl_ext.user_default.blender_tutor"
practice = importlib.import_module(pkg + ".practice")
outside = importlib.import_module(pkg + ".outside")
spotlight = importlib.import_module(pkg + ".spotlight")
checks: dict[str, bool] = {}
timings: dict[str, float] = {}
views: list[dict] = []
states: list[dict] = []


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def shot(name):
    subprocess.run(["import", "-window", "root", str(OUT / f"blender_{name}.png")], check=False, timeout=20)


def dump(name):
    (OUT / f"view_{name}.json").write_text(json.dumps(views[-1], ensure_ascii=False, indent=1), encoding="utf-8")


def view3d():
    win = bpy.context.window_manager.windows[0]
    area = max((a for a in win.screen.areas if a.type == "VIEW_3D"), key=lambda a: a.width * a.height)
    return win, area


port, token = free_port(), secrets.token_hex(8)
mailbox = Mailbox()
server = None


def steps():
    global server
    outside.CONFIG.write_text(json.dumps({"port": port, "token": token, "command": ["true"], "cwd": "/"}), encoding="utf-8")
    server = start_receiver(port, token, states.append, mailbox=mailbox,
                            on_view=lambda v: views.append({**v, "_at": time.perf_counter()}))
    win, area = view3d()
    region = next(r for r in area.regions if r.type == "WINDOW")
    x, y = region.x + region.width * 0.25, region.y + region.height * 0.75  # 시작 화면 닫기
    win.event_simulate(type="MOUSEMOVE", value="NOTHING", x=int(x), y=int(y))
    win.event_simulate(type="LEFTMOUSE", value="PRESS", x=int(x), y=int(y))
    win.event_simulate(type="LEFTMOUSE", value="RELEASE", x=int(x), y=int(y))
    yield 1.0
    bpy.data.objects["Cube"].select_set(True)
    with bpy.context.temp_override(window=win, area=area):
        bpy.ops.tutor.practice_start(course="sword")
    yield 3.0
    checks["애드온이 화면 정보를 앱에 보낸다"] = bool(views) and bool(views[-1].get("practice"))
    checks["앱이 받는 동안 바깥으로 그린다(안 화면 꺼짐)"] = outside.active() and practice.OUTSIDE["on"]
    checks["안의 대화창 단추 자리가 없다"] = not practice._ui["buttons"]
    checks["안의 테두리를 그리지 않는다"] = spotlight.DRAW["frame"] is False
    v = views[-1] if views else {}
    checks["창 자리·크기·pid가 있다"] = all(k in v.get("window", {}) for k in ("x", "y", "w", "h", "pid"))
    checks["대화창 놓을 자리(3D 화면)가 있다"] = bool(v.get("host"))
    checks["커리큘럼과 과정 목록이 같이 온다"] = bool(v.get("courses")) and "map" in (v.get("curriculum") or {})
    shot("1_step")
    dump("1_step")
    before = practice._progress.index, practice._progress.op, practice._progress.asking
    t0 = time.perf_counter()
    for _ in range(20):
        outside.view()
    timings["view_build_ms"] = (time.perf_counter() - t0) / 20 * 1000
    seen = len(views)
    sent_at = time.perf_counter()
    mailbox.send({"do": "press", "action": "next"})
    yield 2.0
    after = practice._progress.index, practice._progress.op, practice._progress.asking
    changed = [v for v in views[seen:] if (v.get("practice") or {}).get("lines") != (views[seen - 1].get("practice") or {}).get("lines")]
    timings["press_to_new_view_ms"] = ((changed[0]["_at"] - sent_at) * 1000) if changed else -1
    checks["앱의 [▶]가 Blender에서 따라 하기를 넘긴다"] = after != before
    mailbox.send({"do": "state"})
    yield 2.0
    checks["앱이 부르면 작업 상태를 조용히 보낸다"] = bool(states) and states[-1].get("_quiet") is True
    while not practice._progress.asking and practice._progress.index < 3:
        mailbox.send({"do": "press", "action": "next"})
        yield 1.0
    yield 1.0
    shot("2_check")
    dump("2_check")
    server.shutdown()
    server.server_close()
    yield outside.ALIVE_SECONDS + 2.0
    checks["앱이 끊기면 Blender 안 화면이 돌아온다"] = not outside.active() and not practice.OUTSIDE["on"]
    yield 1.0
    checks["돌아온 안 대화창에 단추 자리가 있다"] = bool(practice._ui["buttons"])
    shot("3_fallback")


def finish():
    (OUT / "result.json").write_text(json.dumps({"checks": checks, "timings": timings}, ensure_ascii=False, indent=1), encoding="utf-8")
    outside.CONFIG.unlink(missing_ok=True)
    bpy.ops.wm.quit_blender()


it = steps()


def tick():
    try:
        return next(it)
    except StopIteration:
        finish()
    except Exception as error:  # noqa: BLE001
        checks[f"오류: {type(error).__name__}: {error}"] = False
        finish()
    return None


bpy.app.timers.register(tick, first_interval=2.0)
