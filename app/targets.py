"""Places on the Blender screen an answer tells the user to press, as spotlight targets (no API call).

Only the first press of a step is pointed at, because spotlight can find only what is drawn now: a header menu
of a menu path (`Object > Join` -> the Object menu button) and the Location / Rotation / Scale fields. A key
(`Shift + A` > Mesh) has nothing to point at. Menu items inside a closed menu, Properties tabs and other
C-drawn UI cannot be found (see addon/blender_tutor/spotlight.py).

Header menu classes and their Korean labels checked in Blender 5.2.5 (bl_label + pgettext_iface, ko_KR).
"""

from __future__ import annotations

import re

MAX_TARGETS = 3
# first part of a menu path, as the answer writes it (English or the Korean screen) -> menu classes that draw it
MENUS = {
    ("File", "파일"): ["TOPBAR_MT_file"],
    ("Edit", "편집"): ["TOPBAR_MT_edit"],
    ("Render", "렌더"): ["TOPBAR_MT_render"],
    ("Window", "창"): ["TOPBAR_MT_window"],
    ("Help", "도움말"): ["TOPBAR_MT_help"],
    ("View", "뷰"): ["VIEW3D_MT_view", "IMAGE_MT_view", "NODE_MT_view"],
    ("Select", "선택"): ["VIEW3D_MT_select_object", "VIEW3D_MT_select_edit_mesh", "IMAGE_MT_select",
                       "NODE_MT_select"],
    ("Add", "추가"): ["VIEW3D_MT_add", "VIEW3D_MT_mesh_add", "NODE_MT_add"],  # edit mode draws mesh_add as "Add"
    ("Object", "오브젝트"): ["VIEW3D_MT_object"],
    ("Mesh", "메시"): ["VIEW3D_MT_edit_mesh"],
    ("Vertex", "버텍스"): ["VIEW3D_MT_edit_mesh_vertices"],
    ("Edge", "엣지", "에지"): ["VIEW3D_MT_edit_mesh_edges"],
    ("Face", "페이스"): ["VIEW3D_MT_edit_mesh_faces"],
    ("UV",): ["VIEW3D_MT_uv_map", "IMAGE_MT_uvs"],  # the edit mode header draws uv_map as "UV"
    ("Image", "이미지"): ["IMAGE_MT_image"],
    ("Node", "노드"): ["NODE_MT_node"],
}
FIELDS = {  # Object transform fields (Properties > Object > Transform)
    ("Location", "위치"): "location",
    ("Rotation", "회전"): "rotation_euler",
    ("Scale", "스케일"): "scale",
}
_MENU_NAME = {name: classes for names, classes in MENUS.items() for name in names}
_FIELD_NAME = {name: prop for names, prop in FIELDS.items() for name in names}
CODE = re.compile(r"`([^`\n]+)`")
PATH_SPLIT = re.compile(r"\s*[>›]\s*")
# a field named as the thing to type into: `Location`, Location의 Z, 위치 칸, Scale 값
FIELD = re.compile(r"(?<!\w)`?(" + "|".join(map(re.escape, _FIELD_NAME)) + r")`?"
                   r"(?=\s*(?:의\s*)?(?:[XYZ]\b|칸|값))")


def targets(answer: str) -> list[dict]:
    """[{"label": button text part, "target": spotlight target}]: menus first (the steps' presses), then fields,
    each in the order the answer names them."""
    found: list[tuple[int, int, str, dict]] = []
    for m in CODE.finditer(answer):
        if re.search(r"[>›]\s*$", answer[:m.start()]):  # `Shift + A` > `Mesh > UV Sphere`: a key's menu
            continue
        parts = PATH_SPLIT.split(m.group(1).strip())
        if len(parts) > 1 and parts[0] in _MENU_NAME:
            found.append((0, m.start(), f"{parts[0]} 메뉴", {"menu": _MENU_NAME[parts[0]]}))
    for m in FIELD.finditer(answer):
        if re.search(r"[>›]\s*`?$", answer[:m.start()]):  # `Ctrl + A` > `Scale`: a menu item, not the field
            continue
        name = m.group(1)
        found.append((1, m.start(), f"{name} 칸", {"prop": _FIELD_NAME[name], "rna": "Object"}))
    out, seen = [], set()
    for *_, label, target in sorted(found, key=lambda f: f[:2]):
        if label not in seen:
            seen.add(label)
            out.append({"label": label, "target": target})
    return out[:MAX_TARGETS]
