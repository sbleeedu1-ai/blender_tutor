"""3D 화면 속 면·점·오브젝트의 중심을 화면 좌표(창 픽셀, 왼쪽 아래 원점)로 바꿔 캐릭터가 가리키게 한다.

계산 규칙과 투영 검사는 bpy 없이 시험할 수 있게 분리하고, 실제 Blender 호출(bpy·bmesh·view3d_utils)은
함수 안에서만 부른다. 화면 밖이거나 계산이 실패하면 None을 돌려 캐릭터를 띄우지 않는다.
"""

from __future__ import annotations

import math


def target_kind(op: dict | None) -> str | None:
    """이 조작이 3D 화면 안의 면·점·오브젝트를 직접 고르는 단계인가: 'top_face'|'bottom_face'|'vertex'|'light'|'object'|None."""
    if not op:
        return None
    menu = (op.get("menu") or "").strip()
    if menu and menu != "없음":
        return None
    detect = op.get("detect") or ()
    what = op.get("what") or ""
    say = op.get("short") or op.get("say") or ""
    text = f"{what} {say}"
    if any(k == "고른 것 종류" and v == "LIGHT" for k, v in detect):
        return "light"
    if any(k == "고른 면 수" for k, _ in detect) or any(w in text for w in ("위쪽 면", "윗면", "뚜껑 면")):
        return "bottom_face" if any(w in text for w in ("아랫면", "밑면")) else "top_face"
    if any(w in text for w in ("아랫면", "밑면")):
        return "bottom_face"
    if any(k == "고른 점 수" for k, _ in detect) or ("꼭짓점" in what and "고르기" in what):
        return "vertex"
    if "고르기" in what and any(w in what for w in ("정육면체", "원기둥", "물체", "판", "구")):
        return "object"
    return None


def pick_face_center(
    faces: list[tuple[tuple[float, float, float], tuple[float, float, float]]],
    top: bool = True,
) -> tuple[float, float, float] | None:
    """faces: [(world_center, world_normal), ...]. 위쪽(top=True) 또는 아래쪽 면의 중심을 고른다."""
    if not faces:
        return None
    oriented = [c for c, n in faces if (n[2] > 0.3 if top else n[2] < -0.3)]
    pool = oriented or [c for c, _ in faces]
    return max(pool, key=lambda c: c[2]) if top else min(pool, key=lambda c: c[2])


def project_to_window(
    world_pt: tuple[float, float, float] | None,
    region,
    rv3d,
    projector=None,
    box_size: int = 24,
) -> tuple[int, int, int, int] | None:
    """3D 월드 좌표를 3D 화면 region 기준 2D로 투영해 Blender 창 픽셀 상자(x, y, w, h)로 바꾼다.
    카메라 뒤·화면 밖·계산 실패면 None."""
    if world_pt is None or region is None or rv3d is None:
        return None
    if projector is None:
        from bpy_extras import view3d_utils
        from mathutils import Vector

        def projector(reg, r3d, pt):
            return view3d_utils.location_3d_to_region_2d(reg, r3d, Vector(pt))

    try:
        pt2d = projector(region, rv3d, world_pt)
    except (RuntimeError, TypeError, ValueError, AttributeError):
        return None
    if pt2d is None:
        return None
    x, y = float(pt2d[0]), float(pt2d[1])
    if not (math.isfinite(x) and math.isfinite(y)):
        return None
    if x < 0 or x > region.width or y < 0 or y > region.height:
        return None
    half = box_size // 2
    return (round(region.x + x - half), round(region.y + y - half), box_size, box_size)


def _mesh_object(context):
    vl = getattr(context, "view_layer", None)
    ob = getattr(getattr(vl, "objects", None), "active", None) or getattr(context, "active_object", None)
    if ob is not None and ob.type == "MESH" and ob.visible_get():
        return ob
    scene = getattr(context, "scene", None)
    if scene is None:
        return None
    return next((o for o in scene.objects if o.type == "MESH" and o.visible_get()), None)


def world_point(context, kind: str) -> tuple[float, float, float] | None:
    """현재 Blender 장면에서 kind('top_face'|'bottom_face'|'vertex'|'light'|'object')의 3D 중심 좌표."""
    if kind == "light":
        scene = getattr(context, "scene", None)
        ob = next((o for o in scene.objects if o.type == "LIGHT" and o.visible_get()), None) if scene else None
        if ob is None:
            return None
        t = ob.matrix_world.translation
        return (float(t.x), float(t.y), float(t.z))

    ob = _mesh_object(context)
    if ob is None:
        return None
    mat = ob.matrix_world

    if kind == "object":
        from mathutils import Vector
        corners = [mat @ Vector(c) for c in ob.bound_box]
        if not corners:
            t = mat.translation
            return (float(t.x), float(t.y), float(t.z))
        center = sum(corners, Vector((0.0, 0.0, 0.0))) / len(corners)
        return (float(center.x), float(center.y), float(center.z))

    rot = mat.to_3x3()
    if kind in ("top_face", "bottom_face"):
        faces = []
        if ob.mode == "EDIT":
            import bmesh
            bm = bmesh.from_edit_mesh(ob.data)
            for f in bm.faces:
                c = mat @ f.calc_center_median()
                n = (rot @ f.normal).normalized()
                faces.append(((float(c.x), float(c.y), float(c.z)), (float(n.x), float(n.y), float(n.z))))
        else:
            for p in ob.data.polygons:
                c = mat @ p.center
                n = (rot @ p.normal).normalized()
                faces.append(((float(c.x), float(c.y), float(c.z)), (float(n.x), float(n.y), float(n.z))))
        return pick_face_center(faces, top=(kind == "top_face"))

    if kind == "vertex":
        pts = []
        if ob.mode == "EDIT":
            import bmesh
            bm = bmesh.from_edit_mesh(ob.data)
            sel = [mat @ v.co for v in bm.verts if v.select]
            pts = sel or [mat @ v.co for v in bm.verts]
        else:
            pts = [mat @ v.co for v in ob.data.vertices]
        if not pts:
            return None
        top_v = max(pts, key=lambda v: v.z)
        return (float(top_v.x), float(top_v.y), float(top_v.z))

    return None


def pointer_for(context, op: dict | None, say_fallback: str = "") -> dict | None:
    """3D 대상 조작이면 화면 좌표로 투영한 pointer 사전을, 화면 밖·실패·해당 없음이면 None을 돌려준다."""
    kind = target_kind(op)
    if kind is None:
        return None
    try:
        from . import practice
        found = practice._main_view(context)
        if found is None:
            return None
        _window, area, region = found
        rv3d = area.spaces.active.region_3d if area and area.spaces.active else None
        pt = world_point(context, kind)
        box = project_to_window(pt, region, rv3d)
    except (RuntimeError, TypeError, ValueError, AttributeError):
        return None
    if box is None:
        return None
    return {"box": list(box), "say": (op.get("why") or say_fallback), "menu": False, "menu_open": False, "target3d": True}
