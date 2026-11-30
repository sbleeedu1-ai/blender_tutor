"""따라 하기: 과정 파일이 원본과 같고 맞는 꼴인지, 진행(감지·단계 끝 물음·이어하기)이 규칙대로인지. Blender 없이 돈다.

Blender 창에서 실제로 따라 해 보는 검사는 scripts/practice_walk.py(오래 걸려 여기서 돌리지 않음).
"""

import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "addon" / "blender_tutor"))
import course  # noqa: E402


def test_course_json_matches_yaml():
    done = subprocess.run([sys.executable, "scripts/build_courses.py", "--check"], cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + "\n다시 옮기기: uv run python scripts/build_courses.py"


@pytest.mark.parametrize("cid", course.course_ids())
def test_course_is_well_formed(cid):
    c = course.load_course(cid)
    if "common" in c.get("first", []):
        assert c["steps"][0]["label"] == "view-navigate"  # 공통 준비가 앞에 붙음
    if c["result"].endswith(".glb"):  # 소품 과정은 게임용 파일로 끝난다(첫 사진 찍기는 PNG로)
        assert c["steps"][-1]["label"] == "export-gltf"
    for step in c["steps"]:
        assert step["ops"] and step["goal"]
        for kind, value in [*step["done"], *(cond for op in step["ops"] for cond in op["detect"])]:
            assert course.condition_problem(kind, value) is None


@pytest.mark.parametrize("cid", course.course_ids())
def test_walk_covers_every_step(cid):
    walk = json.loads((ROOT / "content/courses/walk" / f"{cid}.json").read_text(encoding="utf-8"))
    steps = course.load_course(cid)["steps"]
    assert [s["label"] for s in walk["steps"]] == [s["label"] for s in steps]
    for w, s in zip(walk["steps"], steps, strict=True):
        assert len(w["ops"]) == len(s["ops"]), s["label"]
        assert w.get("wrong"), f"{s['label']}: 틀린 절차가 하나는 있어야 함"


def snap(**kw):
    base = {"mode": "OBJECT", "objects": 3, "selected": 1, "faces_selected": None, "view": None,
            "op_seq": 0, "last_op": None, "busy": False,
            "active": {"name": "Cube", "scale": [1, 1, 1], "location": [0, 0, 0], "rotation": [0, 0, 0],
                       "dimensions": [2, 2, 2], "modifiers": [], "material_slots": 1, "materials": 1,
                       "materials_missing": 0, "face_materials": ["Material"] * 6}}
    active = kw.pop("active", {})
    base.update(kw)
    base["active"] = {**base["active"], **active}
    return base


def stretch_course():
    return {"id": "t", "name": "t", "steps": copy.deepcopy([s for s in course.load_course("sword")["steps"]
                                                           if s["label"] == "blade-stretch"])}


def test_detects_one_operation_at_a_time_and_asks_at_step_end():
    p = course.Progress(stretch_course())
    p.on_state(snap())
    p.next()  # 고르기는 감지가 없어 [다음]
    assert p.op == 1
    p.on_state(snap(active={"scale": [1, 1, 4]}))  # S Z
    assert p.op == 2
    p.on_state(snap(active={"scale": [0.3, 1, 4]}))
    p.on_state(snap(active={"scale": [0.3, 0.1, 4]}))
    assert p.op == 4 and not p.asking  # 마지막(N 옆 패널)은 감지가 없다
    p.next()
    assert p.complete  # 마지막 조작을 [다음]으로 넘기면 묻지 않고 끝


def test_wrong_axis_does_not_pass():
    p = course.Progress(stretch_course(), {"step": 0, "op": 1})
    p.on_state(snap())
    p.on_state(snap(active={"scale": [4, 4, 4]}))  # S만 눌러 모두 늘림
    assert p.op == 1
    p.on_state(snap(active={"scale": [4, 1, 1]}))  # X로 늘림(기준은 처음 상태)
    assert p.op == 1


def test_other_object_does_not_count():
    p = course.Progress(stretch_course(), {"step": 0, "op": 1})
    p.on_state(snap())
    p.on_state(snap(active={"name": "Other", "scale": [1, 1, 4]}))
    assert p.op == 1


def test_busy_state_waits():
    p = course.Progress(stretch_course(), {"step": 0, "op": 1})
    p.on_state(snap())
    p.on_state(snap(busy=True, active={"scale": [1, 1, 4]}))  # S Z 중(확정 전)
    assert p.op == 1


def test_just_done_operator_must_be_new():
    steps = [{"label": "a", "name": "a", "goal": "", "section": "s",
              "ops": [{"what": "m", "say": "m", "detect": [["방금 조작", "mesh.merge"]]}], "done": []}]
    p = course.Progress({"id": "t", "name": "t", "steps": steps})
    p.on_state(snap(op_seq=5, last_op="mesh.merge"))  # 안내 전에 한 같은 조작
    p.on_state(snap(op_seq=5, last_op="mesh.merge", mode="EDIT_MESH"))
    assert p.op == 0
    p.on_state(snap(op_seq=6, last_op="mesh.merge", mode="EDIT_MESH"))
    assert p.op == 1 and p.asking


def test_decline_then_ask_again_after_change():
    steps = [{"label": "a", "name": "a", "goal": "", "section": "s", "ops": [{"what": "x", "say": "x", "detect": []}],
              "done": [["모디파이어", "BEVEL"]]},
             {"label": "b", "name": "b", "goal": "", "section": "s", "ops": [{"what": "y", "say": "y", "detect": []}], "done": []}]
    p = course.Progress({"id": "t", "name": "t", "steps": steps}, {"step": 0, "op": 1})
    p.on_state(snap())
    p.on_state(snap(active={"modifiers": ["BEVEL"]}))
    assert p.asking
    p.answer(False)
    p.on_state(snap(active={"modifiers": ["BEVEL"]}))
    assert not p.asking  # 같은 상태로는 다시 묻지 않음
    p.on_state(snap(active={"modifiers": ["BEVEL"], "location": [0, 0, 1]}))
    assert p.asking
    p.answer(True)
    assert p.index == 1 and p.finished == ["a"]


def test_saved_progress_resumes():
    c = course.load_course("sword")
    p = course.Progress(c)
    p.go_to(3)
    p.next()
    again = course.Progress(c, json.loads(json.dumps(p.saved())))
    assert (again.index, again.op) == (3, 1)


def test_face_material_change_counts_moved_faces():
    rule = course.CONDITIONS["면 재질 바뀜"]
    m, g = "Material", "갈색"
    assert rule(4, snap(active={"face_materials": [m] * 8 + [g] * 4}), snap(active={"face_materials": [m] * 12}))
    assert not rule(1, snap(active={"face_materials": [m] * 12}), snap(active={"face_materials": [m] * 12}))  # 첫 칸에 다시 Assign
    # 빈 칸을 지우거나 첫 재질을 만들어 재질 없던 면이 재질을 얻은 것은 치지 않는다 (11-26 클라우드 시험에서 물음이 일찍 뜸)
    assert not rule(1, snap(active={"face_materials": [m] * 12}), snap(active={"face_materials": [""] * 4 + [m] * 8}))
    assert rule(4, snap(active={"face_materials": [g] * 4 + [m] * 8}), snap(active={"face_materials": [""] * 4 + [m] * 8})) is False
    assert rule(4, snap(active={"face_materials": [m] * 8 + [g] * 4}), snap(active={"face_materials": [""] * 4 + [m] * 8}))


def test_step_goal_done_early_is_noticed():
    # 감지 없는 조작(창 열기) 차례에 단계 목표(내보내기)까지 해 버려도 묻는다 (Mac에서 놓쳤던 것)
    steps = [{"label": "a", "name": "a", "goal": "", "section": "s",
              "ops": [{"what": "x", "say": "x", "detect": []}, {"what": "y", "say": "y", "detect": [["방금 조작", "export_scene.gltf"]]}],
              "done": [["방금 조작", "export_scene.gltf"]]}]
    p = course.Progress({"id": "t", "name": "t", "steps": steps})
    p.on_state(snap())
    p.on_state(snap(op_seq=1, last_op="export_scene.gltf"))
    assert p.asking


def test_already_met_after_moving_counts():
    # [다음]·단계 고르기로 옮겼을 때 이미 물체 모드면 '물체 모드로 돌아오기'를 넘긴다
    steps = [{"label": "a", "name": "a", "goal": "", "section": "s",
              "ops": [{"what": "m", "say": "m", "detect": [["모드", "OBJECT"]]}, {"what": "y", "say": "y", "detect": []}], "done": []}]
    p = course.Progress({"id": "t", "name": "t", "steps": steps})
    p.on_state(snap())
    p.on_state(snap())
    assert p.op == 0  # 켠 첫 상태는 기준일 뿐
    p.go_to(0)
    p.on_state(snap())
    assert p.op == 1


def test_any_of_listed_operators():
    rule = course.CONDITIONS["방금 조작"]
    assert rule(["mesh.select_linked", "mesh.select_linked_pick"], snap(op_seq=2, last_op="mesh.select_linked_pick"), snap(op_seq=1))
    assert not rule(["mesh.select_linked"], snap(op_seq=2, last_op="mesh.select_all"), snap(op_seq=1))


def test_part_moved_away_does_not_count():
    rule = course.CONDITIONS["닿음"]
    assert rule(1, snap(active={"touching": 1}), snap())
    assert not rule(1, snap(active={"touching": 0}), snap())


def test_two_colors_used():
    rule = course.CONDITIONS["면 재질 종류"]
    assert rule(2, snap(active={"face_materials": ["Material"] * 8 + ["갈색"] * 4}), snap())
    assert not rule(2, snap(active={"face_materials": [""] * 4 + ["Material"] * 8}), snap())


def test_select_mode():
    rule = course.CONDITIONS["고르기 방식"]
    assert rule("선", snap(select_mode="선"), snap())
    assert not rule("선", snap(select_mode=None), snap())  # 두 방식을 함께 켰거나 편집 모드가 아님
    assert course.condition_problem("고르기 방식", "모서리") is not None


def test_photo_conditions_compare_results():
    """첫 사진 찍기: 카메라 보기·F12는 조작 기록에 안 남아 결과로 본다."""
    base = snap(camera_view=False, camera=[7, -7, 5, 63, 0, 46], renders=0, light_energy=1000)
    assert course.met([["카메라 보기", True]], snap(camera_view=True), base)
    assert not course.met([["카메라 움직임", True]], base, base)
    assert course.met([["카메라 움직임", True]], {**base, "camera": [0, -9, 1, 90, 0, 0]}, base)
    assert course.met([["카메라 움직임", False]], base, base)
    assert course.met([["빛 세기 바뀜", True]], {**base, "light_energy": 3000}, base)
    assert course.met([["렌더 늘어남", 1]], {**base, "renders": 1}, base) and not course.met([["렌더 늘어남", 1]], base, base)
    assert course.met([["고른 것 종류", "LIGHT"]], snap(active={"type": "LIGHT"}), base)
    assert course.condition_problem("카메라 보기", 1) and course.condition_problem("고른 것 종류", "Lamp")


def test_header_menu_steps_light_their_last_item():
    """11-30 user: the blue highlight inside an opened menu showed in only a few steps. Every header-menu step names
    the operator of its last item (detection '방금 조작' or practice.MENU_FINAL), except popovers and toggles."""
    import ast
    tree = ast.parse((ROOT / "addon/blender_tutor/practice.py").read_text(encoding="utf-8"))
    final = next(ast.literal_eval(n.value) for n in tree.body
                 if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "MENU_FINAL")
    heads = ("Object > ", "Add > ", "View > ", "Select > ", "Mesh > ", "Edge > ", "Face > ")
    no_row = {"View > Viewport Shading > Material Preview", "View > Sidebar",  # a popover, a toggle: no operator row
              "View > Navigation > Orbit", "View > Navigation > Pan",  # operator_enum rows: spotlight cannot mark them
              "View > Navigation > Zoom In", "View > Navigation > Zoom Out"}  # one operator, two rows
    missing = []
    for cid in course.course_ids():
        for op in (op for step in course.load_course(cid)["steps"] for op in step["ops"]):
            menu = op.get("menu") or ""
            named = any(kind == "방금 조작" for kind, _ in op.get("detect") or ())
            if menu.startswith(heads) and not named and menu not in final and menu not in no_row:
                missing.append(menu)
    assert missing == []
    # each name is drawn by a plain layout.operator() call in Blender's own menus, the one call spotlight can mark
    ui = next(Path("/opt/blender").glob("*/5.2/scripts/startup/bl_ui/space_view3d.py"), None) if Path("/opt/blender").exists() else None
    if ui:
        text = ui.read_text(encoding="utf-8")
        assert [op for op in set(final.values()) if f'.operator("{op}"' not in text] == []


def test_back_revisiting_does_not_auto_advance_and_marks_already_met():
    """11-30: going back with [<] never auto-advances; if the condition is already met it only flags already_met
    until [>] moves forward, and auto-advance resumes only when reaching a fresh step/op."""
    steps = [
        {"label": "s0", "name": "s0", "goal": "", "section": "s",
         "ops": [{"what": "edit", "say": "edit", "detect": [["모드", "EDIT_MESH"]]},
                 {"what": "face", "say": "face", "detect": [["고르기 방식", "면"]]}],
         "done": []},
        {"label": "s1", "name": "s1", "goal": "", "section": "s",
         "ops": [{"what": "obj", "say": "obj", "detect": [["모드", "OBJECT"]]}],
         "done": []},
    ]
    p = course.Progress({"id": "t", "name": "t", "steps": steps})
    p.on_state(snap(mode="OBJECT"))
    # Pressing [<] at the very first step/op (0, 0) does not move back and must keep auto-advance enabled
    p.back()
    assert (p.index, p.op) == (0, 0) and not p.revisiting
    # Normal forward auto-advance on first visit
    p.on_state(snap(mode="EDIT_MESH"))
    assert (p.index, p.op) == (0, 1) and not p.revisiting

    # Go back with [<]: op 0 condition (EDIT_MESH) is already met -> stay on (0, 0) and mark already_met
    p.back()
    assert (p.index, p.op) == (0, 0) and p.revisiting
    assert p.on_state(snap(mode="EDIT_MESH")) is True
    assert (p.index, p.op) == (0, 0) and p.already_met and not p.asking
    # Repeated ticks still do NOT auto-advance
    assert p.on_state(snap(mode="EDIT_MESH")) is False
    assert (p.index, p.op) == (0, 0) and p.already_met

    # Pressing [>] returns to the frontier (0, 1) where auto-advance works again
    p.next()
    assert (p.index, p.op) == (0, 1) and not p.revisiting and not p.already_met
    p.on_state(snap(mode="EDIT_MESH", select_mode="면"))
    assert p.asking
    p.answer(True)
    assert (p.index, p.op) == (1, 0) and not p.revisiting

    # Go back to previous step s0 via [<]: stays on s0 without auto-advancing, shows already_met
    p.back()
    assert (p.index, p.op) == (0, 0) and p.revisiting
    p.on_state(snap(mode="EDIT_MESH", select_mode="면"))
    assert (p.index, p.op) == (0, 0) and p.already_met
    # Stepping forward through s0 via [>] stays revisiting on (0, 1) until reaching fresh frontier s1
    p.next()
    assert (p.index, p.op) == (0, 1) and p.revisiting
    p.on_state(snap(mode="EDIT_MESH", select_mode="면"))
    assert (p.index, p.op) == (0, 1) and p.already_met and not p.asking
    p.next()
    assert (p.index, p.op) == (1, 0) and not p.revisiting and not p.already_met
    # Fresh step s1 auto-advances when condition is met
    p.on_state(snap(mode="OBJECT"))
    assert p.asking


def test_revisiting_rechecks_scene_clears_on_undo_and_shows_done_without_auto_advance():
    """12: revisiting checks real scene condition (not just finished list). Cmd+Z clears the badge back to normal
    guidance; redoing it shows 'done' ('됐어요 ✓') without auto-advancing until [>]."""
    steps = [
        {"label": "s0", "name": "s0", "goal": "", "section": "s",
         "ops": [{"what": "stretch", "say": "stretch", "detect": [["배율 늘어남", "Z"]]}],
         "done": [["배율 늘어남", "Z"]]},
        {"label": "s1", "name": "s1", "goal": "", "section": "s",
         "ops": [{"what": "obj", "say": "obj", "detect": [["모드", "OBJECT"]]}],
         "done": []},
    ]
    p = course.Progress({"id": "t", "name": "t", "steps": steps})
    p.on_state(snap(active={"scale": [1, 1, 1]}))
    p.on_state(snap(active={"scale": [1, 1, 3]}))
    assert p.asking
    p.answer(True)
    assert p.index == 1 and "s0" in p.finished

    # Go back to s0 while scale is still [1, 1, 3] -> 'already' ('이미 됐어요 ✓')
    p.back()
    assert p.index == 0 and p.revisiting
    p.on_state(snap(active={"scale": [1, 1, 3]}))
    assert p.already_met and p.revisit_state == "already" and not p.asking

    # Cmd+Z reverts scale to [1, 1, 1] -> even though s0 is in finished, badge must clear
    assert p.on_state(snap(active={"scale": [1, 1, 1]})) is True
    assert not p.already_met and p.revisit_state == ""

    # User stretches Z again -> shows 'done' ('됐어요 ✓') and waits for [>], no auto-advance
    assert p.on_state(snap(active={"scale": [1, 1, 4]})) is True
    assert p.index == 0 and p.op == 0 and not p.asking
    assert p.already_met and p.revisit_state == "done"


def test_asking_rechecks_condition_and_withdraws_on_undo():
    """13: if Cmd+Z breaks the step's done condition while '됐나요?' is shown, asking turns off and returns to guidance."""
    steps = [
        {"label": "bevel", "name": "bevel", "goal": "", "section": "s",
         "ops": [{"what": "add bevel", "say": "add bevel", "detect": [["모디파이어", "BEVEL"]]}],
         "done": [["모디파이어", "BEVEL"]]},
    ]
    p = course.Progress({"id": "t", "name": "t", "steps": steps})
    p.on_state(snap(active={"modifiers": []}))
    p.on_state(snap(active={"modifiers": ["BEVEL"]}))
    assert p.asking is True

    # Cmd+Z removes BEVEL modifier -> withdraws asking and returns to op 0 guidance
    assert p.on_state(snap(active={"modifiers": []})) is True
    assert p.asking is False and p.op == 0 and "unask 0" in p.events

    # Re-adding BEVEL brings asking back
    assert p.on_state(snap(active={"modifiers": ["BEVEL"]})) is True
    assert p.asking is True


def test_restore_broken_json_and_changed_course_steps():
    """17: broken JSON starts from scratch without raising; removed step label resumes at the nearest step."""
    c = course.load_course("sword")
    # Missing/renamed step label resumes at nearest step index with op=0
    p = course.Progress(c, {"course": "sword", "step": 2, "step_label": "removed-step", "op": 3})
    assert p.index == 2 and p.op == 0
    # Out-of-bounds step clamps to last step
    p2 = course.Progress(c, {"course": "sword", "step": 999, "step_label": "gone", "op": 5})
    assert p2.index == len(c["steps"]) - 1 and p2.op == 0
    # Shifted step order still finds the matching label
    lbl = c["steps"][4]["label"]
    p3 = course.Progress(c, {"course": "sword", "step": 1, "step_label": lbl, "op": 1})
    assert p3.index == 4 and p3.op == 1
    # Garbage types inside saved dict never raise
    p4 = course.Progress(c, {"step": "bad", "op": -3, "finished": "nope", "helped": None})
    assert p4.index == 0 and p4.op == 0 and p4.finished == [] and p4.helped == []

    # practice.restore handles broken JSON without raising (using stubbed bpy)
    import importlib
    import types
    fake_bpy = types.ModuleType("bpy")
    fake_app = types.ModuleType("bpy.app")
    fake_handlers = types.ModuleType("bpy.app.handlers")
    fake_handlers.persistent = lambda f: f
    fake_trans = types.ModuleType("bpy.app.translations")
    fake_trans.pgettext_iface = lambda s, *_a: s
    fake_app.handlers = fake_handlers
    fake_app.translations = fake_trans
    fake_bpy.app = fake_app
    fake_bpy.types = types.SimpleNamespace(
        Operator=object, Menu=object, Panel=object, Header=object, UILayout=object,
        SpaceView3D=object, SpaceProperties=object, SpaceOutliner=object, SpaceNodeEditor=object, SpaceImageEditor=object,
    )
    fake_bpy.props = types.SimpleNamespace(EnumProperty=lambda **k: None, StringProperty=lambda **k: None, IntProperty=lambda **k: None)
    stub_names = ("bpy", "bpy.app", "bpy.app.handlers", "bpy.app.translations",
                  "blf", "bmesh", "gpu", "gpu_extras", "gpu_extras.batch", "mathutils")
    saved_mods = {k: sys.modules.get(k) for k in stub_names}
    try:
        sys.modules["bpy"] = fake_bpy
        sys.modules["bpy.app"] = fake_app
        sys.modules["bpy.app.handlers"] = fake_handlers
        sys.modules["bpy.app.translations"] = fake_trans
        for mod_name in ("blf", "bmesh", "gpu", "gpu_extras", "gpu_extras.batch", "mathutils"):
            m = types.ModuleType(mod_name)
            m.batch_for_shader = lambda *a, **k: None
            m.Vector = lambda *a, **k: a
            sys.modules[mod_name] = m
        scene_broken = {"blender_tutor_practice": "{broken json"}
        ctx = types.SimpleNamespace(scene=scene_broken)
        pkg = types.ModuleType("blender_tutor")
        pkg.__path__ = [str(ROOT / "addon/blender_tutor")]
        sys.modules["blender_tutor"] = pkg
        practice_mod = importlib.import_module("blender_tutor.practice")
        practice_mod.restore(ctx)
        assert practice_mod._progress is None
        ctx_valid = types.SimpleNamespace(scene={"blender_tutor_practice": json.dumps({"course": "sword", "step": 99, "step_label": "missing", "op": 2})})
        practice_mod.restore(ctx_valid)
        assert practice_mod._progress is not None and practice_mod._progress.index == len(c["steps"]) - 1 and practice_mod._progress.op == 0

        # 6: select mode steps (1/2/3 keys) point at the top-left select mode button until already in that mode
        assert practice_mod.point_for({"menu": "없음", "keys": "3", "detect": [["고른 면 수", 1]]}, select_mode="점") == (
            None, {"operator": "object.mode_set", "select": 2})
        # Once already in face select mode, hand off (None) so point3d can point at the 3D top face
        assert practice_mod.point_for({"menu": "없음", "keys": "3", "detect": [["고른 면 수", 1]]}, select_mode="면") is None
        # Pure select-mode target ('고르기 방식') always points at the select mode button
        assert practice_mod.point_for({"menu": "없음", "keys": "3", "detect": [["고르기 방식", "면"]]}, select_mode="면") == (
            None, {"operator": "object.mode_set", "select": 2})
        assert practice_mod.point_for({"menu": "없음", "keys": "1", "detect": []}) == (
            None, {"operator": "object.mode_set", "select": 0})
        assert practice_mod.point_for({"menu": "없음", "keys": "2", "detect": []}) == (
            None, {"operator": "object.mode_set", "select": 1})

        # 7: Mac numpad steps include menu path guidance and build menu_path spotlight target
        op0 = {"menu": "View > Cameras > Active Camera", "keys": "넘버패드 0", "detect": []}
        assert "View > Cameras > Active Camera" in (practice_mod.mac_numpad_note(op0, platform="darwin") or "")
        assert practice_mod.mac_numpad_note(op0, platform="win32") is None
        for key, expect_path in (("넘버패드 0", ["View", "Cameras", "Active Camera"]),
                                 ("넘버패드 1", ["View", "Viewpoint", "Front"]),
                                 ("넘버패드 3", ["View", "Viewpoint", "Right"]),
                                 ("넘버패드 7", ["View", "Viewpoint", "Top"]),
                                 ("넘버패드 5", ["View", "Perspective/Orthographic"]),
                                 ("숫자패드 .", ["View", "Frame Selected"])):
            pt = practice_mod.point_for({"menu": "없음", "keys": key, "detect": []})
            assert pt is not None and pt[1]["menu_path"] == expect_path, (key, pt)

        # 2a & 2b: spotlight exact label matching and step-by-step menu_path highlighting (no substring match!)
        sp_mod = importlib.import_module("blender_tutor.spotlight")
        sp_mod._state.update(
            target={"menu": "VIEW3D_MT_object", "menu_path": ["Object", "Transform", "Scale"], "operator": "transform.resize"},
            phase="shown", hits=0, menu_chain={}, menu_hit=None,
        )
        # Step 1: inside Object menu (depth=0), Transform submenu matches and registers its class
        ctx_obj = {"rows": 0, "hit_row": None, "menu": "VIEW3D_MT_object", "depth": 0}
        assert sp_mod._is_menu_step_target("menu", ("VIEW3D_MT_transform_object",), {"text": "Transform"}, ctx_obj) is True
        assert sp_mod._state["menu_chain"]["VIEW3D_MT_transform_object"] == 1
        assert sp_mod._is_menu_step_target("operator", ("transform.resize",), {"text": "Scale"}, ctx_obj) is False
        # Step 2: inside Transform submenu (depth=1), "Scale Texture Space" must NOT match; only exact "Scale" matches
        ctx_tr = {"rows": 0, "hit_row": None, "menu": "VIEW3D_MT_transform_object", "depth": 1}
        assert sp_mod._is_menu_step_target("operator", ("transform.resize",), {"text": "Scale Texture Space"}, ctx_tr) is False
        assert sp_mod._is_menu_step_target("operator", ("transform.resize",), {"text": "Scale"}, ctx_tr) is True
        # Only one item may match per menu
        ctx_tr["hit_row"] = 2
        assert sp_mod._is_menu_step_target("operator", ("transform.resize",), {"text": "Scale"}, ctx_tr) is False

        # Review regression 1: Add > Mesh > Cylinder where menu lists BOTH VIEW3D_MT_add and VIEW3D_MT_mesh_add
        sp_mod._state.update(
            target={"menu": ["VIEW3D_MT_add", "VIEW3D_MT_mesh_add"], "menu_path": ["Add", "Mesh", "Cylinder"],
                    "operator": "mesh.primitive_cylinder_add"},
            phase="shown", hits=0, menu_chain={}, menu_hit=None,
        )
        cls_add = type("VIEW3D_MT_add", (), {"bl_label": "Add"})
        cls_mesh = type("VIEW3D_MT_mesh_add", (), {"bl_label": "Mesh"})
        assert sp_mod._menu_depth(cls_add, sp_mod._state["target"]) == 0
        ctx_add = {"rows": 0, "hit_row": None, "menu": "VIEW3D_MT_add", "depth": 0}
        assert sp_mod._is_menu_step_target("menu", ("VIEW3D_MT_mesh_add",), {"text": "Mesh"}, ctx_add) is True
        # Opening VIEW3D_MT_mesh_add resolves to depth=1 (from menu_chain / bl_label), NOT 0, so Cylinder highlights
        assert sp_mod._menu_depth(cls_mesh, sp_mod._state["target"]) == 1
        ctx_mesh = {"rows": 0, "hit_row": None, "menu": "VIEW3D_MT_mesh_add", "depth": 1}
        assert sp_mod._is_menu_step_target("operator", ("mesh.primitive_cylinder_add",), {"text": "Cylinder"}, ctx_mesh) is True

        # Review regression 2: direct shortcut submenu (Ctrl+A -> Apply), pie menu (Z), and non-menu target (Add Modifier)
        sp_mod._state.update(
            target={"menu": "VIEW3D_MT_object", "menu_path": ["Object", "Apply", "Scale"], "operator": "object.transform_apply"},
            phase="shown", hits=0, menu_chain={}, menu_hit=None,
        )
        cls_apply = type("VIEW3D_MT_object_apply", (), {"bl_label": "Apply"})
        assert sp_mod._menu_depth(cls_apply, sp_mod._state["target"]) == 1
        assert sp_mod._is_pie_menu("VIEW3D_MT_shading_pie") is True

        class _FakeLayout:
            active_default = False
            direction = "VERTICAL"

            def operator(self, op, text=""):
                return None

        # Non-menu target (Add Modifier button) opening OBJECT_MT_modifier_add must NOT flag wrong=True
        sp_mod._state.update(target={"operator": "wm.call_menu"}, phase="shown", menu_chain={}, menu_hit=None, menu_at=0.0)
        cls_mod = type("OBJECT_MT_modifier_add", (), {"bl_label": "Add Modifier"})
        wrapped_mod = sp_mod._make_draw(cls_mod, lambda self, ctx: self.layout.operator("object.modifier_add", text="Bevel"), True)
        wrapped_mod(types.SimpleNamespace(layout=_FakeLayout()), types.SimpleNamespace(region=types.SimpleNamespace(type="WINDOW")))
        ms = sp_mod.menu_status()
        assert ms is not None and ms["open"] is True and ms["wrong"] is False

        # Z pie menu under View > Viewport Shading > Material Preview must NOT flag wrong=True
        sp_mod._state.update(
            target={"menu": "VIEW3D_MT_view", "menu_path": ["View", "Viewport Shading", "Material Preview"]},
            phase="shown", menu_chain={}, menu_hit=None, menu_at=0.0,
        )
        cls_pie = type("VIEW3D_MT_shading_pie", (), {"bl_label": "Viewport Shading"})
        wrapped_pie = sp_mod._make_draw(cls_pie, lambda self, ctx: self.layout.operator("view3d.shading", text="Material Preview"), True)
        wrapped_pie(types.SimpleNamespace(layout=_FakeLayout()), types.SimpleNamespace(region=types.SimpleNamespace(type="WINDOW")))
        ms_pie = sp_mod.menu_status()
        assert ms_pie is not None and ms_pie["open"] is True and ms_pie["wrong"] is False

        # Round-2 regression 1: operator-only target without menu/menu_path still highlights inside a popup menu
        lit = []

        class _TrackLayout:
            active_default = False
            direction = "VERTICAL"

            def operator(self, op, text=""):
                if self.active_default:
                    lit.append(op)
                return None

        sp_mod._state.update(
            target={"operator": "object.shade_smooth"}, phase="shown", hits=0, menu_chain={}, menu_hit=None, menu_at=0.0,
        )
        cls_ctx = type("VIEW3D_MT_object_context_menu", (), {"bl_label": "Object Context Menu"})
        wrapped_ctx = sp_mod._make_draw(cls_ctx, lambda self, ctx: self.layout.operator("object.shade_smooth", text="Shade Smooth"), True)
        wrapped_ctx(types.SimpleNamespace(layout=_TrackLayout()), types.SimpleNamespace(region=types.SimpleNamespace(type="WINDOW")))
        ms_op = sp_mod.menu_status()
        assert lit == ["object.shade_smooth"] and ms_op is not None and ms_op["row"] == 0 and ms_op["wrong"] is False

        # Round-2 regression 2: update_pointing distinguishes menu="없음" steps (Tab vs numpad 0 vs numpad 1)
        shown_targets = []
        sp_mod.show = lambda tgt: (shown_targets.append(dict(tgt)), sp_mod._state.update(target=dict(tgt)))
        sp_mod.hide = lambda: sp_mod._state.update(target=None)
        practice_mod._point.update(want=None, since=0.0, menu_was_open=False)
        practice_mod._ui["folded"] = False
        steps_none = [
            {"label": "s0", "name": "s0", "goal": "", "section": "s", "done": [],
             "ops": [{"what": "tab", "say": "tab", "menu": "없음", "keys": "Tab", "detect": []},
                     {"what": "cam", "say": "cam", "menu": "없음", "keys": "넘버패드 0", "detect": []},
                     {"what": "front", "say": "front", "menu": "없음", "keys": "넘버패드 1", "detect": []}]}
        ]
        practice_mod._progress = course.Progress({"id": "t", "name": "t", "steps": steps_none})
        fake_ctx = types.SimpleNamespace(mode="OBJECT", window_manager=types.SimpleNamespace(windows=[]))
        practice_mod.update_pointing(fake_ctx)
        practice_mod._progress.next()
        practice_mod.update_pointing(fake_ctx)
        practice_mod._progress.next()
        practice_mod.update_pointing(fake_ctx)
        assert len(shown_targets) == 3
        assert shown_targets[0] == {"operator": "object.mode_set"}
        assert shown_targets[1]["menu_path"] == ["View", "Cameras", "Active Camera"]
        assert shown_targets[2]["menu_path"] == ["View", "Viewpoint", "Front"]
    finally:
        for k in list(sys.modules):
            if k == "blender_tutor" or k.startswith("blender_tutor."):
                sys.modules.pop(k, None)
        for k, v in saved_mods.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v


def test_assign_steps_include_edit_mode_orange_selection_note():
    """16: Edit Mode material Assign steps include the one-line Tab/Object Mode check note in sword & shield courses."""
    expected = "선택 주황색 때문에 색이 안 보이면 Tab으로"
    for cid in ("sword", "shield"):
        c = course.load_course(cid)
        color_step = next(s for s in c["steps"] if s["label"] == "color-parts")
        assert expected in color_step.get("check_note", "")
        assign_ops = [op for op in color_step["ops"] if op.get("menu") == "Properties > Material > Assign"]
        assert assign_ops and all(expected in op["say"] for op in assign_ops)


def test_revisiting_multi_op_step_and_apply_scale_shows_already_met():
    """Mac fix 3: revisiting earlier ops after later ops modified other axes (blade-stretch S Z -> S X -> S Y) or
    steps combining '방금 조작' + scene state (apply-scale) must show '이미 됐어요 ✓' without auto-advancing,
    and still clear on Cmd+Z and show '됐어요 ✓' on redo."""
    # 1) Multi-op step (blade-stretch): S Z -> S X -> S Y, then [<] back to S X and S Z
    p = course.Progress(stretch_course())
    p.on_state(snap(active={"scale": [1, 1, 1], "dimensions": [2, 2, 2]}))
    p.next()  # op 0 (manual select) -> op 1 (S Z)
    p.on_state(snap(active={"scale": [1, 1, 4], "dimensions": [2, 2, 8]}))  # op 1 done -> op 2 (S X)
    p.on_state(snap(active={"scale": [0.3, 1, 4], "dimensions": [0.6, 2, 8]}))  # op 2 done -> op 3 (S Y)
    p.on_state(snap(active={"scale": [0.3, 0.1, 4], "dimensions": [0.6, 0.2, 8]}))  # op 3 done -> op 4
    assert p.op == 4

    final_snap = snap(active={"scale": [0.3, 0.1, 4], "dimensions": [0.6, 0.2, 8]})
    # [<] to op 3 (S Y): already met
    p.back()
    assert p.op == 3 and p.revisiting
    assert p.on_state(final_snap) is True
    assert p.op == 3 and p.already_met and p.revisit_state == "already"
    # [<] to op 2 (S X): Y was modified later, still already met!
    p.back()
    assert p.op == 2 and p.revisiting
    assert p.on_state(final_snap) is True
    assert p.op == 2 and p.already_met and p.revisit_state == "already"
    # [<] to op 1 (S Z): X and Y were modified later, still already met!
    p.back()
    assert p.op == 1 and p.revisiting
    assert p.on_state(final_snap) is True
    assert p.op == 1 and p.already_met and p.revisit_state == "already"
    # Cmd+Z reverts Z back to 1.0 -> badge clears
    assert p.on_state(snap(active={"scale": [0.3, 0.1, 1], "dimensions": [0.6, 0.2, 2]})) is True
    assert not p.already_met and p.revisit_state == ""
    # Redo S Z -> shows '됐어요 ✓' ('done'), no auto-advance
    assert p.on_state(snap(active={"scale": [0.3, 0.1, 3.5], "dimensions": [0.6, 0.2, 7]})) is True
    assert p.op == 1 and p.already_met and p.revisit_state == "done" and not p.asking

    # 2) '방금 조작' + scene state (apply-scale): going back shows '이미 됐어요 ✓' while scale == [1,1,1]
    apply_steps = [
        {"label": "apply-scale", "name": "apply-scale", "goal": "", "section": "s",
         "ops": [{"what": "apply", "say": "apply",
                  "detect": [["방금 조작", "object.transform_apply"], ["배율", [1, 1, 1]]]}],
         "done": [["배율", [1, 1, 1]]]},
        {"label": "next-step", "name": "next", "goal": "", "section": "s",
         "ops": [{"what": "x", "say": "x", "detect": []}], "done": []},
    ]
    p2 = course.Progress({"id": "t", "name": "t", "steps": apply_steps})
    p2.on_state(snap(op_seq=1, active={"scale": [0.3, 0.1, 4]}))
    p2.on_state(snap(op_seq=2, last_op="object.transform_apply", active={"scale": [1, 1, 1]}))
    assert p2.asking
    p2.answer(True)
    assert p2.index == 1
    p2.back()
    assert p2.index == 0 and p2.revisiting
    assert p2.on_state(snap(op_seq=2, last_op="object.transform_apply", active={"scale": [1, 1, 1]})) is True
    assert p2.already_met and p2.revisit_state == "already"

    # 3) Restored from .blend (no saved baselines): going back into finished blade-stretch and stepping to op 1 (S Z)
    # must NOT overwrite _saved_bases with current snapshot, so absolute done condition (크기 비율 >= 2) still flags already_met
    sword = course.load_course("sword")
    blade_idx = next(i for i, s in enumerate(sword["steps"]) if s["label"] == "blade-stretch")
    p3 = course.Progress(sword, {
        "course": "sword", "step": blade_idx + 1, "step_label": sword["steps"][blade_idx + 1]["label"],
        "op": 0, "finished": ["view-navigate", "blade-stretch"],
    })
    stretched = snap(active={"scale": [0.3, 0.1, 4], "dimensions": [0.6, 0.2, 8]})
    p3.on_state(stretched)
    p3.back()  # into blade-stretch op 0
    assert p3.index == blade_idx and p3.op == 0 and p3.revisiting
    p3.next()  # into blade-stretch op 1 (S Z, relative scale check) while still revisiting
    assert p3.index == blade_idx and p3.op == 1 and p3.revisiting
    assert (blade_idx, 1) not in p3._saved_bases
    assert p3.on_state(stretched) is True
    assert p3.already_met and p3.revisit_state == "already" and not p3.asking
    # If cube is no longer stretched (dimensions [2, 2, 2]), badge clears; redoing S Z shows '됐어요 ✓' without auto-advance
    assert p3.on_state(snap(active={"scale": [1, 1, 1], "dimensions": [2, 2, 2]})) is True
    assert not p3.already_met and p3.revisit_state == ""
    assert p3.on_state(snap(active={"scale": [1, 1, 3.5], "dimensions": [2, 2, 7]})) is True
    assert p3.index == blade_idx and p3.op == 1 and not p3.asking
    assert p3.already_met and p3.revisit_state == "done"


def test_header_region_popup_menu_detection_and_navigation_no_point():
    """Mac fixes 1, 2, 5:
    - Header dropdown menus in Blender 5.2 draw with region.type == 'HEADER' and must still be treated as popups
      (marking Transform with ▶/icon, lighting ONLY Scale not Scale Texture Space, and detecting wrong menus like Add).
    - Mouse navigation steps (View > Navigation > Orbit/Zoom/Pan) must NOT point at the View menu."""
    import importlib
    import types

    fake_bpy = types.ModuleType("bpy")
    fake_app = types.ModuleType("bpy.app")
    fake_handlers = types.ModuleType("bpy.app.handlers")
    fake_handlers.persistent = lambda f: f
    fake_trans = types.ModuleType("bpy.app.translations")
    fake_trans.pgettext_iface = lambda s, *_a: s
    fake_app.handlers = fake_handlers
    fake_app.translations = fake_trans
    fake_bpy.app = fake_app
    fake_bpy.types = types.SimpleNamespace(
        Operator=object, Menu=object, Panel=object, Header=object, UILayout=object,
        SpaceView3D=object, SpaceProperties=object, SpaceOutliner=object, SpaceNodeEditor=object, SpaceImageEditor=object,
        VIEW3D_MT_transform_object=type("VIEW3D_MT_transform_object", (), {"bl_label": "Transform"}),
    )
    fake_bpy.props = types.SimpleNamespace(EnumProperty=lambda **k: None, StringProperty=lambda **k: None, IntProperty=lambda **k: None)
    stub_names = ("bpy", "bpy.app", "bpy.app.handlers", "bpy.app.translations",
                  "blf", "bmesh", "gpu", "gpu_extras", "gpu_extras.batch", "mathutils")
    saved_mods = {k: sys.modules.get(k) for k in stub_names}
    try:
        sys.modules["bpy"] = fake_bpy
        sys.modules["bpy.app"] = fake_app
        sys.modules["bpy.app.handlers"] = fake_handlers
        sys.modules["bpy.app.translations"] = fake_trans
        for mod_name in ("blf", "bmesh", "gpu", "gpu_extras", "gpu_extras.batch", "mathutils"):
            m = types.ModuleType(mod_name)
            m.batch_for_shader = lambda *a, **k: None
            m.Vector = lambda *a, **k: a
            sys.modules[mod_name] = m
        pkg = types.ModuleType("blender_tutor")
        pkg.__path__ = [str(ROOT / "addon/blender_tutor")]
        sys.modules["blender_tutor"] = pkg
        practice_mod = importlib.import_module("blender_tutor.practice")
        sp_mod = importlib.import_module("blender_tutor.spotlight")

        # Mac fix 2: mouse navigation steps never point at View menu
        for nav in ("Orbit", "Zoom In", "Zoom Out", "Pan"):
            assert practice_mod.point_for({"menu": f"View > Navigation > {nav}", "keys": "가운데 버튼 누른 채 끌기", "detect": []}) is None
        # Real View menu steps still point at View menu
        assert practice_mod.point_for({"menu": "View > Frame Selected", "keys": "숫자패드 .", "detect": []}) is not None

        # Mac fix 1 & 5: HEADER region popup menus are recognized; only *_editor_menus are excluded
        calls = []

        class _RecLayout:
            active_default = False
            direction = "VERTICAL"

            def menu(self, cls_name, text="", icon="NONE", **kw):
                calls.append(("menu", cls_name, text, icon, self.active_default))
                return None

            def operator(self, op_id, text="", **kw):
                calls.append(("op", op_id, text, self.active_default))
                return None

        sp_mod._state.update(
            target={"menu": "VIEW3D_MT_object", "menu_path": ["Object", "Transform", "Scale"], "operator": "transform.resize"},
            phase="shown", hits=0, menu_chain={}, menu_siblings={}, menu_hit=None, menu_at=0.0,
        )
        hdr_ctx = types.SimpleNamespace(region=types.SimpleNamespace(type="HEADER"))

        # Static header bar (*_editor_menus) must NOT trigger menu_status
        cls_hdr = type("VIEW3D_MT_editor_menus", (), {"bl_label": ""})
        sp_mod._make_draw(cls_hdr, lambda self, c: self.layout.menu("VIEW3D_MT_object"), True)(
            types.SimpleNamespace(layout=_RecLayout()), hdr_ctx)
        assert sp_mod.menu_status() is None

        # Opening VIEW3D_MT_object in HEADER region marks Transform with ▶ + FORWARD and sets menu_open/depth=0/row=0
        calls.clear()
        cls_obj = type("VIEW3D_MT_object", (), {"bl_label": "Object"})
        def _draw_obj(self, _c):
            self.layout.menu("VIEW3D_MT_transform_object")
            self.layout.menu("VIEW3D_MT_object_parent")
        sp_mod._make_draw(cls_obj, _draw_obj, True)(types.SimpleNamespace(layout=_RecLayout()), hdr_ctx)
        ms = sp_mod.menu_status()
        assert ms is not None and ms["open"] is True and ms["wrong"] is False
        assert ms["depth"] == 0 and ms["row"] == 0 and ms["next_label"] == "Transform"
        assert calls[0] == ("menu", "VIEW3D_MT_transform_object", "▶ Transform", "FORWARD", True)

        # Opening VIEW3D_MT_transform_object in HEADER region highlights ONLY Scale, NOT Scale Texture Space
        calls.clear()
        cls_tr = type("VIEW3D_MT_transform_object", (), {"bl_label": "Transform"})
        def _draw_tr(self, _c):
            self.layout.operator("transform.translate", text="Move")
            self.layout.operator("transform.resize", text="Scale")
            self.layout.operator("transform.resize", text="Scale Texture Space")
        sp_mod._make_draw(cls_tr, _draw_tr, True)(types.SimpleNamespace(layout=_RecLayout()), hdr_ctx)
        ms2 = sp_mod.menu_status()
        assert ms2 is not None and ms2["depth"] == 1 and ms2["row"] == 1 and ms2["next_label"] == "Scale"
        assert calls == [
            ("op", "transform.translate", "Move", False),
            ("op", "transform.resize", "Scale", True),
            ("op", "transform.resize", "Scale Texture Space", False),
        ]

        # Opening unrelated VIEW3D_MT_add in HEADER region flags wrong=True with expected="Object"
        cls_add = type("VIEW3D_MT_add", (), {"bl_label": "Add"})
        sp_mod._make_draw(cls_add, lambda self, c: self.layout.menu("VIEW3D_MT_mesh_add"), True)(
            types.SimpleNamespace(layout=_RecLayout()), hdr_ctx)
        ms_wrong = sp_mod.menu_status()
        assert ms_wrong is not None and ms_wrong["open"] is True and ms_wrong["wrong"] is True
        assert ms_wrong["expected"] == "Object"

        # Viewport event after settle time clears menu immediately
        assert sp_mod.note_viewport_event(sp_mod._state["menu_at"] + sp_mod.MENU_SETTLE_SECONDS + 0.05) is True
        assert sp_mod.menu_status() is None
    finally:
        for k in list(sys.modules):
            if k == "blender_tutor" or k.startswith("blender_tutor."):
                sys.modules.pop(k, None)
        for k, v in saved_mods.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v

