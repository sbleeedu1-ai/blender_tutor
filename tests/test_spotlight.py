"""화면 위 안내: spotlight finds a button's place on a real Blender screen (needs Blender + Xvfb: pytest -m blender)."""

import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

pytestmark = pytest.mark.blender

ROOT = Path(__file__).resolve().parent.parent
BLENDER = os.environ.get("BLENDER", "/opt/blender/current/blender")
TARGETS = [
    {"prop": "location", "rna": "Object"},      # vector field in Properties > Object > Transform
    {"menu": "VIEW3D_MT_add"},                  # header menu button "Add"
    {"prop": "show_gizmo", "rna": "SpaceView3D"},  # icon toggle in the 3D View header
    {"panel": "OBJECT_PT_transform"},           # a whole panel
    {"prop": "lens", "rna": "Camera"},          # not on screen
    {"menu": ["VIEW3D_MT_mesh_add", "VIEW3D_MT_add"]},  # any of several (what app/targets.py sends)
]

PROBE = """
import importlib.util, json, sys, traceback
import bpy
out, targets, module = sys.argv[-3], json.loads(sys.argv[-2]), sys.argv[-1]
spec = importlib.util.spec_from_file_location("spotlight", module)
sp = importlib.util.module_from_spec(spec); spec.loader.exec_module(sp)
for area in bpy.context.screen.areas:
    if area.type == "PROPERTIES":
        area.spaces.active.context = "OBJECT"
steps, results = [], []
for target in targets:
    steps += [("show", target), ("wait",), ("wait",), ("read", target), ("hide",)]
regions = {}
def tick():
    try:
        if not steps:
            for window in bpy.context.window_manager.windows:
                for i, area in enumerate(window.screen.areas):
                    for region in area.regions:
                        regions[f"{i}/{area.type}/{region.type}"] = [region.x, region.y, region.width, region.height]
            json.dump({"results": results, "regions": regions, "unit": sp._widget_height()}, open(out, "w"))
            bpy.ops.wm.quit_blender()
            return None
        step = steps.pop(0)
        if step[0] == "show":
            sp.show(step[1])
        elif step[0] == "read":
            found = {"/".join(map(str, k)): v for k, v in sp.found().items()}
            results.append({"target": step[1], "status": sp.status(), "found": found, "menu": sp.menu_status()})
        elif step[0] == "hide":
            sp.hide()
        return 0.4
    except Exception:
        json.dump({"error": traceback.format_exc()}, open(out, "w"))
        bpy.ops.wm.quit_blender()
bpy.app.timers.register(tick, first_interval=1.5)
"""


@pytest.fixture(scope="module")
def probe(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("spotlight")
    out = tmp / "out.json"
    cmd = ["xvfb-run", "-a", "-s", "-screen 0 1600x900x24", BLENDER, "--factory-startup", "--python-expr", PROBE,
           "--", str(out), json.dumps(TARGETS), str(ROOT / "addon/blender_tutor/spotlight.py")]
    log = subprocess.run(cmd, env={**os.environ, "WAYLAND_DISPLAY": ""}, capture_output=True, text=True,
                         timeout=180).stdout
    got = json.loads(out.read_text())
    assert "error" not in got, got.get("error")
    return got, log


def inside(box, region):
    x, y, w, h = box
    rx, ry, rw, rh = region
    return rx <= x and ry <= y and x + w <= rx + rw and y + h <= ry + rh


def test_wrapped_draws_raise_nothing(probe):
    _, log = probe
    assert "Python script error" not in log, log


def test_finds_each_python_drawn_target_in_its_region(probe):
    got, _ = probe
    unit = got["unit"]
    by_target = {json.dumps(r["target"]): r for r in got["results"]}
    expect = {  # target -> (area type, region type, rows high)
        json.dumps(TARGETS[0]): ("PROPERTIES", "WINDOW", 3),
        json.dumps(TARGETS[1]): ("VIEW_3D", "HEADER", 1),
        json.dumps(TARGETS[2]): ("VIEW_3D", "HEADER", 1),
        json.dumps(TARGETS[5]): ("VIEW_3D", "HEADER", 1),
    }
    for key, (area, region_type, rows) in expect.items():
        result = by_target[key]
        assert result["status"]["hits"] >= 1, result
        assert result["menu"] is None, result  # closed header bar (VIEW3D_MT_editor_menus) must never report menu_open
        [(where, box)] = result["found"].items()
        assert where.split("/")[1:] == [area, region_type], result
        assert inside(box, got["regions"][where]), (box, got["regions"][where])
        assert rows * unit * 0.8 <= box[3] <= rows * unit * 1.4, (key, box, unit)  # 3 rows for X/Y/Z


def test_panel_is_bigger_than_its_field(probe):
    got, _ = probe
    field, panel = got["results"][0]["found"], got["results"][3]["found"]
    [(where, panel_box)] = panel.items()
    field_box = field[where]
    assert panel_box[2] >= field_box[2] and panel_box[3] > 3 * field_box[3] // 2


def test_target_not_on_screen_is_not_found(probe):
    got, _ = probe
    assert got["results"][4]["found"] == {} and got["results"][4]["status"]["hits"] == 0


WATCH = """
import importlib, json, sys, bpy
addon = importlib.import_module("bl_ext.user_default.blender_tutor")
addon.watch_targets(json.loads(addon.CONFIG.read_text(encoding="utf-8")))
bpy.app.timers.register(lambda: bpy.ops.wm.quit_blender(), first_interval=float(sys.argv[-1]))
"""


def test_helper_window_target_is_framed_and_reported(tmp_path):
    """The whole way: the window's Pointer -> the installed add-on's watching thread -> spotlight -> /pointed."""
    from app.receiver import Pointer, start_receiver

    env = {**os.environ, "BLENDER_USER_RESOURCES": str(tmp_path / "blender"), "WAYLAND_DISPLAY": ""}
    subprocess.run([sys.executable, "-m", "app.install", "--blender", BLENDER], env=env, cwd=ROOT, check=True,
                   timeout=300, stdout=subprocess.DEVNULL)
    config = json.loads((tmp_path / "blender/extensions/user_default/blender_tutor/config.json").read_text())
    pointer, reports, got = Pointer(), [], threading.Event()
    server = start_receiver(config["port"], config["token"], lambda _s: None, pointer,
                            lambda seq, found: (reports.append((seq, found)), got.set()))
    blender = subprocess.Popen(["xvfb-run", "-a", "-s", "-screen 0 1600x900x24", BLENDER, "--python-expr", WATCH,
                                "--", "40"], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        for target, expect in (({"menu": ["VIEW3D_MT_object"]}, True), ({"prop": "lens", "rna": "Camera"}, False)):
            got.clear()
            seq = pointer.point(target)
            assert got.wait(30), (target, reports)
            assert reports[-1] == (seq, expect), (target, reports)
    finally:
        blender.kill()
        log = blender.communicate()[0]
        server.shutdown()
        server.server_close()
    assert "Python script error" not in log and "Traceback" not in log, log


REVIEW_PROBE = """
import bpy, json, sys
sys.path.insert(0, sys.argv[-2])
from blender_tutor import curriculum, scene_review as sr
out = {}
out["start"] = curriculum.scene_facts(bpy.context)
bpy.ops.mesh.primitive_plane_add(location=(3, 0, 0))
bpy.context.object.scale = (2, 1, 1)
out["plane"] = curriculum.scene_facts(bpy.context)
f3 = curriculum.cm.units_by_id(curriculum.curriculum())["F03"]["review"]
out["F03"] = sr.review(f3, out["plane"])
bpy.app.handlers.render_complete.append(curriculum._on_render)
scene = bpy.context.scene
scene.render.engine, scene.render.resolution_x, scene.render.resolution_y = "BLENDER_WORKBENCH", 32, 32
bpy.ops.render.render()
out["after_render"] = curriculum.scene_facts(bpy.context)["rendered"]
bpy.app.handlers.load_post.append(curriculum._on_load)
bpy.ops.wm.read_homefile(use_factory_startup=True)
out["after_load"] = curriculum.scene_facts(bpy.context)["rendered"]
json.dump(out, open(sys.argv[-1], "w"), ensure_ascii=False)
"""


def test_scene_facts_on_real_scene(tmp_path):
    """작품 검사(curriculum.scene_facts)가 실제 장면에서 재는 값. 이 파일이 CI의 Blender 작업에서 돌아 여기 둔다."""
    out = tmp_path / "out.json"
    subprocess.run([BLENDER, "-b", "--factory-startup", "--python-expr", REVIEW_PROBE, "--", str(ROOT / "addon"), str(out)],
                   check=True, capture_output=True, timeout=120)
    got = json.loads(out.read_text(encoding="utf-8"))
    cube = got["start"]["meshes"]
    assert [m["name"] for m in cube] == ["Cube"] and cube[0]["tris"] == 12 and cube[0]["open_edges"] == 0
    assert got["start"]["lights"] == 1 and got["start"]["camera"] is True and got["start"]["saved"] is False
    plane = next(m for m in got["plane"]["meshes"] if m["name"] == "Plane")
    assert plane["open_edges"] == 4 and plane["scale"] == [2, 1, 1] and plane["slots"] == 0 and plane["uv"] is True
    # 공장 장면에는 카메라와 빛이 있지만, 카메라 보기와 렌더는 아직 안 했다
    assert [r["ok"] for r in got["F03"]] == [True, True, False, False]
    assert got["start"]["camera_view"] is False and got["start"]["rendered"] is False
    assert got["after_render"] is True and got["after_load"] is False  # 새 파일에서는 앞 파일의 렌더를 치지 않음
