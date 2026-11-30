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
