"""The bench driver plays real key/menu events in Blender (needs Blender + Xvfb: pytest -m blender)."""

import shutil
from pathlib import Path

import pytest

from bench import run as run_mod
from bench.run import passed

pytestmark = pytest.mark.blender

ADD_AND_MOVE = [
    {"do": "menu", "path": "Add > Mesh > Monkey"},
    {"do": "key", "keys": "G Z"},
    {"do": "type", "text": "2"},
    {"do": "key", "keys": "Enter"},
]


# Menu pictures are read by a subscription worker, never the API (11-30 user). Readings of the pictures these tests
# make are kept in tests/menu_readings; a picture without one (another screen, fonts) skips the test as before.
READINGS = Path(__file__).resolve().parent / "menu_readings"


@pytest.fixture(autouse=True)
def menu_readings(tmp_path, monkeypatch):
    folder = tmp_path / "menu_readings"
    folder.mkdir()
    for p in READINGS.glob("*.out.txt"):
        shutil.copy2(p, folder / p.name)
    monkeypatch.setattr(run_mod, "MENU_DIR", folder)


def run_job(job, out):
    result = run_mod.run_job(job, out)
    if result.get("pending"):
        pytest.skip(f"no worker reading for this screen yet: {result['pending']}")
    return result



def test_menu_and_keys_change_the_scene(tmp_path):
    result = run_job({"actions": ADD_AND_MOVE, "checks": [
        {"name": "monkey added", "expr": "obj('Suzanne').type == 'MESH'"},
        {"name": "moved up 2", "expr": "approx(obj('Suzanne').location.z, 2)"},
    ]}, tmp_path)
    assert passed(result), result


def test_wrong_shortcut_does_not_pass(tmp_path):
    # Shift+G opens "Select Grouped", it does not move anything: the check must fail.
    actions = ADD_AND_MOVE[:1] + [{"do": "key", "keys": "Shift+G"}, {"do": "key", "keys": "Esc"}]
    result = run_job({"actions": actions, "checks": [
        {"name": "moved up 2", "expr": "approx(obj('Suzanne').location.z, 2)"},
    ]}, tmp_path)
    assert not passed(result)


def test_menu_label_not_on_screen_fails(tmp_path):
    result = run_job({"actions": [{"do": "menu", "path": "Add > Mesh > Banana"}], "checks": [
        {"name": "anything added", "expr": "len(D.objects) > 3"},
    ]}, tmp_path)
    assert not passed(result)


def test_property_label_must_match_screen(tmp_path):
    ok = {"do": "set", "owner": "D.objects['Cube']", "prop": "location", "value": [0, 0, 1], "label": "Location"}
    # The label names another field: a person following the answer changes that field, so the bench does too.
    bad = {**ok, "label": "Scale"}
    assert passed(run_job({"actions": [ok], "checks": [{"name": "z", "expr": "obj('Cube').location.z == 1"}]},
                          tmp_path / "ok"))
    result = run_job({"actions": [bad], "checks": [{"name": "z", "expr": "obj('Cube').location.z == 1"}]},
                     tmp_path / "bad")
    assert not passed(result) and result["steps"][0]["label_redirect"] == "location -> scale"


def test_korean_menu_path(tmp_path):
    result = run_job({"language": "ko_KR", "actions": [{"do": "menu", "path": "추가 > 메시 > 원숭이"}], "checks": [
        {"name": "monkey added", "expr": "any(o.type == 'MESH' and len(o.data.vertices) == 507 for o in D.objects)"},
    ]}, tmp_path)
    assert passed(result), result


def test_menu_path_must_match_screen_exactly(tmp_path):
    # F3 search alone would accept these; the bench reads the highlighted result and compares.
    for i, path in enumerate(["Object > Apply > Rotations", "Apply > Rotation"]):
        result = run_job({"actions": [{"do": "menu", "path": path}], "checks": [
            {"name": "ran", "expr": "True"}]}, tmp_path / str(i))
        assert not passed(result), path


def test_keys_move_the_default_cube(tmp_path):
    # Runs without an API key, so CI still plays real key events in Blender.
    result = run_job({"actions": ADD_AND_MOVE[1:], "checks": [
        {"name": "moved up 2", "expr": "approx(obj('Cube').location.z, 2)"},
    ]}, tmp_path)
    assert passed(result), result


def test_submenu_pick_and_adjust_last_operation(tmp_path):
    # Shift+A, Mesh > Cylinder in one pick, then F9-panel Vertices 12: one 12-sided cylinder.
    result = run_job({"actions": [
        {"do": "key", "keys": "Shift+A"}, {"do": "pick", "label": "Mesh > Cylinder"},
        {"do": "redo", "props": {"vertices": 12}, "labels": {"vertices": "Vertices"}},
    ], "checks": [
        {"name": "12 sides", "expr": "len(obj('Cylinder').data.vertices) == 24"},
        {"name": "only one", "expr": "len([o for o in D.objects if o.name.startswith('Cylinder')]) == 1"},
    ]}, tmp_path)
    assert passed(result), result


def test_pie_pick_uses_the_items_direction(tmp_path):
    # Z opens the shading pie; a person clicks "Wireframe" (the W slot). A label not in the pie fails.
    result = run_job({"actions": [{"do": "key", "keys": "Z"}, {"do": "pick", "label": "Wireframe"}], "checks": [
        {"name": "wireframe", "expr": "view3d().shading.type == 'WIREFRAME'"}]}, tmp_path / "ok")
    assert passed(result), result
    result = run_job({"actions": [
        {"do": "set", "owner": "C.scene.cursor", "prop": "location", "value": [1, 2, 3]},
        {"do": "key", "keys": "Shift+S"}, {"do": "pick", "label": "Cursor to World Origin"},
    ], "checks": [{"name": "cursor at origin", "expr": "C.scene.cursor.location.length < 1e-4"}]}, tmp_path / "snap")
    assert passed(result), result
    result = run_job({"actions": [{"do": "key", "keys": "Z"}, {"do": "pick", "label": "Banana"}], "checks": [
        {"name": "ran", "expr": "True"}]}, tmp_path / "bad")
    assert not passed(result)


def test_confirmation_pick_and_wrong_item_fails(tmp_path):
    # X in Object Mode asks "Delete selected objects?": picking Delete deletes; a label that is not there fails.
    result = run_job({"actions": [{"do": "key", "keys": "X"}, {"do": "pick", "label": "Delete"}], "checks": [
        {"name": "deleted", "expr": "'Cube' not in D.objects"}]}, tmp_path / "ok")
    assert passed(result), result
    result = run_job({"actions": [{"do": "key", "keys": "X"}, {"do": "pick", "label": "Mesh > Cylinder"}], "checks": [
        {"name": "ran", "expr": "True"}]}, tmp_path / "bad")
    assert not passed(result)


def test_ok_after_a_picked_item_whose_dialog_was_already_confirmed(tmp_path):
    # 11-29 E21·G15: "U > Smart UV Project > OK" -- picking the item already pressed its dialog's OK, so the
    # answer's OK step is that same click, not a menu item that failed to run.
    result = run_job({"actions": [{"do": "key", "keys": "Tab"}, {"do": "key", "keys": "A"}, {"do": "key", "keys": "U"},
                                  {"do": "pick", "label": "Smart UV Project"}, {"do": "pick", "label": "OK"}],
                      "checks": [{"name": "unwrapped", "expr": "len(obj('Cube').data.uv_layers) > 0"}]}, tmp_path)
    assert passed(result), result


def test_xray_is_logged_per_operator(tmp_path):
    # op_log() records whether X-Ray was on when each operator ran (box select through the mesh needs it).
    result = run_job({"actions": [
        {"do": "key", "keys": "Tab"}, {"do": "key", "keys": "Alt+Z"},
        {"do": "drag", "from": [-4, -4, 0], "to": [4, 4, 0]}, {"do": "key", "keys": "Alt+Z"},
    ], "checks": [
        {"name": "box select with X-Ray", "expr": "any(e['op'] == 'VIEW3D_OT_select_box' and e['xray'] "
                                                  "for e in op_log())"},
        {"name": "X-Ray off again", "expr": "not view3d().shading.show_xray"},
    ]}, tmp_path)
    assert passed(result), result


def test_pick_in_menu_that_does_not_search(tmp_path):
    # Ctrl+P "Set Parent To" runs the underlined item on typing; the bench reads the rows and uses the arrows.
    setup = [{"do": "operator", "op": "mesh.primitive_uv_sphere_add", "props": {"location": [3, 0, 0]}},
             {"do": "select_objects", "names": ["Sphere", "Cube"], "active": "Cube"}]
    for label, expr in [("Object (Keep Transform)", "obj('Sphere').parent == obj('Cube')"),
                        ("Object (Without Inverse)", "obj('Sphere').parent == obj('Cube') and "
                                                     "obj('Sphere').matrix_parent_inverse.is_identity")]:
        result = run_job({"setup": setup, "actions": [{"do": "key", "keys": "Ctrl+P"}, {"do": "pick", "label": label}],
                          "checks": [{"name": "parented", "expr": expr}]}, tmp_path / label[:12])
        assert passed(result), (label, result)


MAT = "D.materials['Material'].node_tree"


def test_node_editor_add_link_and_unlink(tmp_path):
    # Add an Image Texture node and drag its Alpha into Principled BSDF's Alpha, then take the link off again.
    add = {"do": "add_node", "tree": MAT, "type": "ShaderNodeTexImage", "label": "Image Texture"}
    link = {"do": "link", "tree": MAT, "from": "Image Texture.Alpha", "to": "Principled BSDF.Alpha"}
    linked = ("any(lk.from_node.name == 'Image Texture' and lk.from_socket.name == 'Alpha' and "
              f"lk.to_socket.name == 'Alpha' for lk in {MAT}.links)")
    new_image = [{"do": "operator", "op": "image.new", "props": {"name": "bake", "width": 64, "height": 64},
                  "label": "New"},
                 {"do": "set", "owner": f"{MAT}.nodes['Image Texture']", "prop": "image",
                  "value": {"id": "images", "name": "bake"}, "label": "Image"},
                 {"do": "select_node", "tree": MAT, "node": "Principled BSDF"},
                 {"do": "operator", "op": "image.save_as", "props": {"filepath": "bake.png"}, "image": "bake",
                  "label": "Save As"}]
    result = run_job({"actions": [add, link] + new_image, "checks": [
        {"name": "linked", "expr": linked},
        {"name": "image in the node", "expr": f"{MAT}.nodes['Image Texture'].image.name == 'bake'"},
        {"name": "clicked node is active", "expr": f"{MAT}.nodes.active.name == 'Principled BSDF'"},
        {"name": "image saved", "expr": "(OUT / 'bake.png').exists()"},
    ]}, tmp_path / "ok")
    assert passed(result), result
    unlink = {"do": "unlink", "tree": MAT, "to": "Principled BSDF.Alpha"}
    result = run_job({"actions": [add, link, unlink], "checks": [{"name": "unlinked", "expr": f"not ({linked})"}]},
                     tmp_path / "unlink")
    assert passed(result), result
    # The label must be the node's name on screen, and a socket the node does not show fails.
    for i, actions in enumerate([[{**add, "label": "Noise Texture"}],
                                 [add, {**link, "from": "Image Texture.Banana"}],
                                 [add, {**link, "to": "Principled BSDF.Opacity"}]]):
        result = run_job({"actions": actions, "checks": [{"name": "ran", "expr": "True"}]}, tmp_path / f"bad{i}")
        assert not passed(result), actions


def test_median_field_moves_the_selection(tmp_path):
    # N panel > Item > Median Z: the selected top vertices of a cube at z=1 land at global z 3 (local 2).
    actions = [{"do": "set", "owner": "D.objects['Cube']", "prop": "location", "value": [0, 0, 1]},
               {"do": "key", "keys": "Tab"}, {"do": "select_elements", "elem": "vert", "where": "z > 1.5"},
               {"do": "median", "axis": "z", "value": 3, "space": "global"}]
    result = run_job({"actions": actions, "checks": [
        {"name": "top at local z 2", "expr": "sorted(round(v.co.z, 4) for v in obj('Cube').data.vertices) == "
                                             "[-1.0] * 4 + [2.0] * 4"}]}, tmp_path / "global")
    assert passed(result), result
    actions[-1] = {"do": "median", "axis": "z", "value": 3}  # the panel opens on Local
    result = run_job({"actions": actions, "checks": [
        {"name": "top at local z 3", "expr": "sorted(round(v.co.z, 4) for v in obj('Cube').data.vertices) == "
                                             "[-1.0] * 4 + [3.0] * 4"}]}, tmp_path / "local")
    assert passed(result), result


def test_geometry_nodes_modifier_input_by_its_name(tmp_path):
    from bench.cases import scene_file

    mod = "D.objects['Window'].modifiers['GeometryNodes']"
    ok = {"do": "set", "owner": mod, "prop": "Frame Width", "value": 0.2, "label": "Frame Width"}
    check = [{"name": "0.2", "expr": f"approx({mod}.properties.inputs.Socket_2.value, 0.2, 1e-5)"}]
    result = run_job({"scene": scene_file("gn_windows"), "actions": [ok], "checks": check}, tmp_path / "ok")
    assert passed(result), result
    result = run_job({"scene": scene_file("gn_windows"), "actions": [{**ok, "prop": "Banana"}], "checks": check},
                     tmp_path / "bad")
    assert not passed(result)


def test_operator_button_label(tmp_path):
    # The button's own text is a top-level "label". Button texts often differ from the operator name (the modifier
    # menu's "Delete" runs Remove Modifier), so a word that does not fit is only noted.
    # The material New button fills the active slot, as the button in the Material tab does.
    ok = [{"do": "operator", "op": "object.material_slot_add", "label": "+"},
          {"do": "operator", "op": "material.new", "label": "New"}]
    result = run_job({"actions": ok, "checks": [{"name": "new material in the new slot", "expr":
                      "[s.material.name if s.material else None for s in obj('Cube').material_slots] == "
                      "['Material', 'Material.001']"}]}, tmp_path / "ok")
    assert passed(result), result
    bad = [{"do": "operator", "op": "object.material_slot_add", "label": "Assign"}]
    result = run_job({"actions": bad, "checks": [{"name": "ran", "expr": "True"}]}, tmp_path / "bad")
    assert "Assign" in str(result["steps"][0].get("label_unverified")), result


def test_uv_editor_click_at_uv_point(tmp_path):
    from bench.cases import scene_file

    # The UV Editor of an unwrapped cube (face select, UV sync on): a click inside one piece picks that face only.
    result = run_job({"scene": scene_file("uv_prop"), "actions": [
        {"do": "click", "area": "IMAGE_EDITOR", "at": [0.1, 0.1]},
    ], "checks": [{"name": "one face", "expr": "sum(p.select for p in obj('Cube').data.polygons) == 1"}]}, tmp_path)
    assert passed(result), result
