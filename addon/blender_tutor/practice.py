"""따라 하기(Blender 쪽): 0.2초마다 작업 상태를 요약해 진행(course.Progress)에 넘기고, 안내를 3D 화면에 보인다.

- 안내 카드: 3D 화면 아래쪽 가운데에 지금 할 조작을 글로 그린다(사이드바를 닫아도 남는다).
- 3D 화면 머리줄: [따라 하기 ▼] 과정 고르기, 진행 중이면 단계 번호·[◀]·[다음 ▶]·자세히, 단계 끝 물음의 [다음 단계로]·[계속 고치기].
- 사이드바 '도우미' 탭: 단계 설명·조작 목록·자주 막히는 곳·설명서 링크·단계 고르기.
- 진행은 장면에 적어 .blend 파일과 함께 저장된다. 파일을 다시 열면 그 자리부터 이어 한다.
"""

from __future__ import annotations

import json
import math
import re
import sys
import time
from pathlib import Path

import blf
import bmesh
import bpy
import gpu
from bpy.app.handlers import persistent
from bpy.app.translations import pgettext_iface
from gpu_extras.batch import batch_for_shader
from mathutils import Vector

from . import course as course_mod
from . import hud_style as S
from . import spotlight, video_course
from .hud_style import (
    BASE_SOLID,
    BRAND,
    BUDDY_SHINE,
    CAP_EDGE,
    CAP_FACE,
    CAP_LINE_OFF,
    CAP_TEXT,
    DONE_GREEN,
    EDGE,
    EYE,
    GLASS,
    LINK_LINE,
    MUTED,
    NEXT_OP,
    PAL,
    PATH_DIM,
    PATH_NOW,
    QUIET,
    RULE,
    SECONDARY,
    SECONDARY_EDGE,
    SHADOW,
    SHADOW_ALPHAS,
    STAY,
    TEXT,
    TIP_BG,
    TRACK,
)

PROP = "blender_tutor_practice"  # 장면에 적는 진행(JSON 글)
INTERVAL = 0.2
MANUAL = "https://docs.blender.org/manual/en/5.2/"

_progress: course_mod.Progress | None = None
OUTSIDE = {"on": False}  # 바깥 도우미 앱이 그리는 중이면 Blender 안에는 아무것도 그리지 않는다(outside.py가 정함)
_ops = {"seen": set(), "seq": 0, "last": None, "renders": 0}  # 사람이 한 조작 기록(window_manager.operators)을 따라간 것
_draw_handles: list = []  # (공간 종류, 손잡이, 영역 종류)
HOST_TYPES = {"VIEW_3D": "SpaceView3D", "IMAGE_EDITOR": "SpaceImageEditor", "NODE_EDITOR": "SpaceNodeEditor",
              "TEXT_EDITOR": "SpaceTextEditor"}


def host_area(screen):
    """대화창을 띄울 화면 하나: 가장 큰 3D 화면. 그 3D 화면이 글을 읽을 수 없을 만큼 작으면(room_class가 tiny,
    11-26 Mac Scripting에서 지시가 '…'만 남음) 같은 창에서 읽을 수 있는 가장 큰 그림·노드·글 편집기 화면으로 옮긴다.
    3D 화면이 없으면(Rendering·Compositing) 가장 큰 그림·노드·글 화면. 기준: design_system.md 8절 '아주 작은 화면'."""
    scale = bpy.context.preferences.system.ui_scale
    views = [a for a in screen.areas if a.type == "VIEW_3D"]
    others = [a for a in screen.areas if a.type in HOST_TYPES and a.type != "VIEW_3D"]
    view = max(views, key=lambda a: a.width * a.height) if views else None
    if view is not None and room_class(view.width, view.height, scale) != "tiny":
        return view
    readable = [a for a in others if room_class(a.width, a.height, scale) != "tiny"]
    if readable:
        return max(readable, key=lambda a: a.width * a.height)
    return view or (max(others, key=lambda a: a.width * a.height) if others else None)
_tab_handle = None
_last_export = ""  # 마지막으로 내보낸 glTF 파일 경로


# --- 작업 상태 요약 ---------------------------------------------------------------------------

def op_name(bl_idname: str) -> str:
    """OBJECT_OT_join -> object.join"""
    prefix, sep, rest = bl_idname.partition("_OT_")
    return f"{prefix.lower()}.{rest}" if sep else bl_idname


def note_ops(operators, record: bool = True) -> None:
    """조작 기록에 새로 생긴 것을 차례 번호와 함께 센다. 기록에는 사람이 키·메뉴로 한 조작만 남는다."""
    current = [(op.as_pointer(), op.bl_idname) for op in operators]
    if record:
        for pointer, idname in current:
            if pointer not in _ops["seen"]:
                add_op(op_name(idname))
    _ops["seen"] = {p for p, _ in current}


def add_op(name: str) -> None:
    _ops["seq"] += 1
    _ops["last"] = name


@persistent
def _on_render(*_):
    """렌더가 끝날 때마다 센다. F12 렌더는 조작 기록에 남지 않는다(11-29 5.2.5 xvfb에서 확인)."""
    _ops["renders"] += 1


def _camera_view(context) -> bool:
    """가장 큰 3D 화면이 카메라 눈으로 보고 있나(넘버패드 0)."""
    areas = [a for w in context.window_manager.windows for a in w.screen.areas if a.type == "VIEW_3D"]
    if not areas:
        return False
    r3d = max(areas, key=lambda a: a.width * a.height).spaces.active.region_3d
    return r3d is not None and r3d.view_perspective == "CAMERA"


def _camera_pose(scene) -> list[float] | None:
    cam = scene.camera
    if cam is None:
        return None
    return [round(v, 4) for v in (*cam.matrix_world.translation, *cam.matrix_world.to_euler())]


def glTF2_post_export_callback(export_settings):
    """glTF 내보내기가 끝나면 Blender의 glTF 내보내기가 켜진 애드온에서 이 이름을 찾아 부른다.

    glTF 내보내기는 조작 기록에 남지 않아 여기서 '방금 조작'에 넣는다(Blender 5.2 io_scene_gltf2/__init__.py에서 확인).
    """
    global _last_export
    add_op("export_scene.gltf")
    _last_export = export_settings.get("gltf_filepath", "")


def _view(context):
    areas = [a for w in context.window_manager.windows for a in w.screen.areas if a.type == "VIEW_3D"]
    if not areas:
        return None
    r3d = max(areas, key=lambda a: a.width * a.height).spaces.active.region_3d
    return {"distance": r3d.view_distance, "rotation": list(r3d.view_rotation), "center": list(r3d.view_location)}


FACE_LIMIT = 50_000  # 이보다 면이 많으면 재질 칸별 면 수를 세지 않는다(0.2초마다 세기엔 무거움)


def face_materials(ob, mode: str) -> list[str] | None:
    """면마다 쓰는 재질 이름(빈 칸은 ""), 면 차례대로. 칸 번호가 아니라 이름이라 빈 칸을 지워 번호가 당겨져도 그대로다.
    편집 모드에서는 메시 데이터가 늦게 바뀌어 bmesh로 센다."""
    if ob.type != "MESH" or len(ob.data.polygons) > FACE_LIMIT:
        return None
    names = [s.material.name if s.material else "" for s in ob.material_slots] or [""]
    if mode == "EDIT_MESH" and ob.mode == "EDIT":
        indices = [f.material_index for f in bmesh.from_edit_mesh(ob.data).faces]
    else:
        indices = [p.material_index for p in ob.data.polygons]
    return [names[min(i, len(names) - 1)] for i in indices]


def mesh_shape(ob, mode: str) -> str | None:
    """막 더한 기본 도형이 무엇인지 꼴(이어진 방식)로 가린다. 이름은 화면 언어에 따라 바뀌어 보지 않는다.

    정육면체: 점 8·면 6. 원기둥: 4각보다 큰 면(뚜껑) 2개. 구(UV): 세모 면이 있고 V-E+F=2. 도넛: V-E+F=0.
    """
    if ob.type != "MESH" or mode == "EDIT_MESH" or len(ob.data.polygons) > FACE_LIMIT:
        return None
    me = ob.data
    v, e, f = len(me.vertices), len(me.edges), len(me.polygons)
    sides = [p.loop_total for p in me.polygons]
    if v == 8 and f == 6 and all(n == 4 for n in sides):
        return "정육면체"
    if sum(n > 4 for n in sides) == 2:
        return "원기둥"
    if v - e + f == 0:
        return "도넛"
    if v - e + f == 2 and 3 in sides:
        return "구"
    return None


TOUCH_LIMIT = 50  # 물체가 이보다 많으면 닿음을 세지 않는다
TOUCH_GAP = 0.1  # 두 물체 가운데 작은 쪽의 가장 긴 길이에 이 비율을 곱한 만큼 떨어진 것까지 닿은 것으로 친다(눈대중으로 붙인 틈)


def _world_box(ob) -> tuple[Vector, Vector]:
    corners = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
    return (Vector([min(c[i] for c in corners) for i in range(3)]),
            Vector([max(c[i] for c in corners) for i in range(3)]))


def touching(ob, scene) -> int | None:
    """활성 물체와 둘레 상자(bound box)가 닿거나 겹치는 다른 메시 물체 수. 모양이 아니라 상자로 어림한다."""
    meshes = [o for o in scene.objects if o.type == "MESH" and o != ob and o.visible_get()]
    if ob.type != "MESH" or len(meshes) > TOUCH_LIMIT:
        return None
    lo, hi = _world_box(ob)
    size = max(hi - lo)
    count = 0
    for other in meshes:
        olo, ohi = _world_box(other)
        gap = TOUCH_GAP * min(size, max(ohi - olo))
        if all(lo[i] <= ohi[i] + gap and olo[i] <= hi[i] + gap for i in range(3)):
            count += 1
    return count


def snapshot(context) -> dict:
    ob = context.view_layer.objects.active
    active = None
    if ob is not None:
        active = {"name": ob.name, "type": ob.type, "scale": list(ob.scale), "location": list(ob.location),
                  "rotation": [math.degrees(a) for a in ob.rotation_euler], "dimensions": list(ob.dimensions), "modifiers": [m.type for m in ob.modifiers],
                  "material_slots": len(ob.material_slots),
                  "materials": len({s.material.name for s in ob.material_slots if s.material}),
                  "materials_missing": sum(s.material is None for s in ob.material_slots),
                  "face_materials": face_materials(ob, context.mode), "shape": mesh_shape(ob, context.mode),
                  "touching": touching(ob, context.scene)}
    faces = None
    if context.mode == "EDIT_MESH" and ob is not None and ob.type == "MESH" and context.tool_settings.mesh_select_mode[2]:
        faces = ob.data.total_face_sel  # 편집 모드에서 Blender가 세어 두는 수
    select_mode = None
    if context.mode == "EDIT_MESH":
        on = [name for name, flag in zip(course_mod.SELECT_MODES, context.tool_settings.mesh_select_mode, strict=True) if flag]
        select_mode = on[0] if len(on) == 1 else None  # Shift로 둘을 같이 켠 것은 어느 하나로 치지 않는다
    return {"mode": context.mode, "objects": len(context.scene.objects), "selected": len(context.selected_objects),
            "active": active, "faces_selected": faces, "select_mode": select_mode,
            "view": _view(context), "op_seq": _ops["seq"], "last_op": _ops["last"],
            "camera_view": _camera_view(context), "camera": _camera_pose(context.scene), "renders": _ops["renders"],
            "light_energy": round(sum(o.data.energy for o in context.scene.objects if o.type == "LIGHT"), 3),
            "busy": any(op.bl_idname != "TUTOR_OT_practice_clicks" for w in context.window_manager.windows
                        for op in w.modal_operators)}


# --- 진행 저장·불러오기 --------------------------------------------------------------------------

def courses() -> dict[str, dict]:
    return {cid: course_mod.load_course(cid) for cid in course_mod.course_ids()}


CATALOG = Path(__file__).resolve().parent / "video_catalog.json"


def user_courses_dir() -> Path:
    """사용자가 영상으로 만든 과정을 두는 곳(이 컴퓨터에만). 확장 프로그램의 사용자 폴더, 안 되면 Blender 설정 폴더."""
    try:
        return Path(bpy.utils.extension_path_user(__package__, path="courses", create=True))
    except (ValueError, AttributeError, OSError):
        return Path(bpy.utils.user_resource("CONFIG", path="blender_tutor_courses", create=True))


def catalog() -> dict:
    return json.loads(CATALOG.read_text(encoding="utf-8"))


def save_user_course(course: dict) -> Path:
    folder = user_courses_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{course['id']}.json"
    path.write_text(json.dumps(course, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if folder not in course_mod.USER_FOLDERS:
        course_mod.USER_FOLDERS.append(folder)
    _COURSE_ITEMS.clear()  # 과정 고르기 목록을 다시 만든다
    return path


def start(course_id: str, context, step: str = "") -> None:
    """step: a step label to begin at (the curriculum's unit, 11-30 Mac: ▶ on F07 went back to the course's first step).
    The same course already running keeps its progress and only moves there."""
    global _progress
    if _progress is None or _progress.course["id"] != course_id:
        _progress = course_mod.Progress(course_mod.load_course(course_id))
        _progress.on_state(snapshot(context))
    at = next((i for i, s in enumerate(_progress.steps) if step and s["label"] == step), None)
    if at is not None:
        _progress.go_to(at)
    save(context)
    redraw(context)


def stop(context) -> None:
    global _progress
    _progress = None
    if PROP in context.scene:
        del context.scene[PROP]


def save(context) -> None:
    if _progress is not None:
        context.scene[PROP] = json.dumps(_progress.saved(), ensure_ascii=False)


def restore(context) -> None:
    """열린 파일에 적힌 진행을 되살린다(없으면 진행 없음). 깨진 JSON이면 예외 없이 처음부터 시작한다."""
    global _progress
    _progress = None
    text = context.scene.get(PROP)
    if not text:
        return
    try:
        saved = json.loads(text) if isinstance(text, str) else None
    except (ValueError, TypeError):
        print("[도우미] 저장된 진행 기록이 깨져 있어 처음부터 시작해요.")
        return
    if not isinstance(saved, dict):
        print("[도우미] 저장된 진행 기록 형식이 잘못되어 처음부터 시작해요.")
        return
    cid = saved.get("course")
    if not isinstance(cid, str) or cid not in course_mod.course_ids():
        print(f"[도우미] 이 파일의 연습 과정 {cid!r}을 찾지 못했어요.")
        return
    try:
        _progress = course_mod.Progress(course_mod.load_course(cid), saved)
    except (OSError, ValueError, TypeError, KeyError):
        print("[도우미] 진행 기록을 불러오지 못해 처음부터 시작해요.")
        _progress = None


def state() -> dict | None:
    """도우미 창·시험에 넘기는 지금 진행(진행이 없으면 None)."""
    if _progress is None:
        return None
    p = _progress
    op = p.operation
    return {"course": p.course["id"], "course_name": p.course["name"], "step": p.index + 1, "steps": len(p.steps),
            "step_label": p.step["label"], "step_name": p.step["name"], "op": p.op, "ops": len(p.step["ops"]),
            "operation": op["what"] if op else None, "asking": p.asking, "complete": p.complete,
            "finished": list(p.finished), "helped": list(p.helped), "events": list(p.events), "last_export": _last_export}


@persistent
def _on_load(*_):
    use_fonts(FONT_FILES)  # 파일을 열면 Blender가 읽어 둔 글꼴을 비운다(번호는 그대로인데 글이 안 그려짐, 11-26 Mac에서 찾고 5.2.5 실행으로 확인)
    restore(bpy.context)
    note_ops(bpy.context.window_manager.operators, record=False)


@persistent
def _on_save(*_):
    save(bpy.context)


def tick():
    context = bpy.context
    prev_seq = _ops["seq"]
    note_ops(context.window_manager.operators)
    if _ops["seq"] != prev_seq:
        spotlight.clear_menu()
    if _progress is not None and context.scene is not None:
        _ensure_clicks(context)
        if _progress.on_state(snapshot(context)):
            if _ui["folded"] and not _ui["unseen"]:
                _ui["unseen"], _ui["since"] = True, time.monotonic()
            save(context)
            redraw(context)
        update_pointing(context)
        if _ui["flash"] and time.monotonic() > _ui["flash"][1]:
            _ui["flash"] = None
            redraw(context)
        if _ui["folded"]:
            pose = buddy_pose(time.monotonic())
            if pose != _ui["pose"]:  # 움직임이 바뀔 때만 다시 그린다
                _ui["pose"] = pose
                redraw(context)
    return INTERVAL


def redraw(context) -> None:
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            if area.type in HOST_TYPES:
                area.tag_redraw()


# --- 글 --------------------------------------------------------------------------------------

LABEL = re.compile(r"\[\[(.+?)\]\]")


def ui_name(name: str) -> str:
    """화면 이름 하나: 한국어 화면이면 '스케일(Scale)', 아니면 'Scale'. 번역은 이 Blender의 것을 쓴다."""
    shown = pgettext_iface(name)
    if shown == name:
        shown = pgettext_iface(name, "Operator")
    return name if shown == name else f"{shown}({name})"


CTRL_KEY = re.compile(r"Ctrl \+ ((?:Shift \+ |Alt \+ )*)(\w+)")
# macOS의 Blender 키맵은 Ctrl 조합마다 Cmd 조합을 하나 더 두고 메뉴에는 Cmd(⌘)로 보인다. 아래 키(Ctrl만 누를 때)는 빼고.
# (Blender 5.2 scripts/modules/bl_keymap_utils/platform_helpers.py keyconfig_data_oskey_from_ctrl_for_macos, 소스 코드)
MAC_CTRL_ONLY = {"H", "M", "W", "Space", "Tab"}


def mac_keys(text: str) -> str:
    """Mac이면 안내의 'Ctrl + J'를 메뉴에 보이는 대로 '⌘ + J'로 바꾼다(Ctrl + J도 되지만 메뉴와 맞춘다)."""
    def sub(m):
        if not m.group(1) and m.group(2) in MAC_CTRL_ONLY:
            return m.group(0)
        return f"⌘ + {m.group(1)}{m.group(2)}"
    return CTRL_KEY.sub(sub, text)


def shown_text(text: str) -> str:
    text = LABEL.sub(lambda m: " > ".join(ui_name(part.strip()) for part in m.group(1).split(">")), text)
    return mac_keys(text) if sys.platform == "darwin" else text


def wrap(text: str, width: float, size: float, fid: int = 0) -> list[str]:
    """글을 width 픽셀 안에 들어가게 줄을 나눈다(빈 줄은 문단 사이). blf로 실제 글자 폭을 잰다(fid: 글꼴 번호)."""
    blf.size(fid, size)
    lines: list[str] = []
    for para in text.split("\n"):
        if not para.strip():
            lines.append("")
            continue
        line = ""
        for word in para.split(" "):
            trial = f"{line} {word}" if line else word
            if blf.dimensions(fid, trial)[0] <= width or not line:
                line = trial
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


def card_lines() -> tuple[str, list[str], str]:
    """(머리말, 본문, 꼬리말)"""
    p = _progress
    step = p.step
    head = f"{p.course['name']} · {p.index + 1}/{len(p.steps)}단계 · {step['name']}"
    if p.complete:
        result = p.course.get("result", "")
        did = "파일로 내보냈어요" if result.endswith(".glb") else "파일로 저장했어요"
        return head, [f"완성했어요! {result} {did}. 수고하셨어요."], "다른 과정은 ☰(과정·커리큘럼)에서 고를 수 있어요."
    op = p.operation
    if p.asking:
        nxt = p.steps[p.index + 1]["name"] if p.index + 1 < len(p.steps) else None
        ask = "목표 모양이 됐는지 보고 골라 주세요."
        ask += " 맞으면 다음 단계로 가요." if nxt else " 맞으면 과정을 마쳐요."
        return head, [ask], "엄지 버튼(됐어요)이나 손바닥 버튼(조금 더)을 눌러 주세요."
    if op is None:
        return head, [f"이 단계에서 할 조작은 다 했어요. 목표: {shown_text(step['goal'])}"], \
            "모양이 이렇게 되었으면 주황 ▶ 버튼을 눌러 주세요."
    foot = f"조작 {p.op + 1}/{len(step['ops'])}"
    if not op.get("detect"):
        foot += " · 다 되면 주황 ▶ 버튼을 눌러 주세요."
    return head, [shown_text(op["say"])], foot


# --- 3D 화면의 대화창 ------------------------------------------------------------------------
# 화면 가운데 아래 미연시 대화창처럼 지금 할 일을 보인다. 접으면 오른쪽 아래 작은 동그라미만 남는다(2026-11-26 사용자 시안).
# 누르기는 따로 도는 모달 조작(TUTOR_OT_practice_clicks)이 받는다: 대화창 단추 위를 누르면 먹고, 아니면 그대로 넘긴다.

# 모양은 시안 S3 "Blender + 은은한 유리"(11-26 사용자 "의견대로 해봐"): Blender 패널 회색에 살짝 비치는 바탕,
# 위쪽 가는 빛줄, 포인트는 지금 Blender 테마의 고른 단추 색(기본 테마 #4772b3). 주황은 Blender의 '고른 것' 색이라 피함.
# 스타일 R2 자막형(11-26 사용자 고름): 검은 반투명 바탕, 왼쪽 주황 막대, 주황 이름표. 주황은 대화창·이름표·아이콘에만 쓰고
# 물체 근처 표시는 다른 색(Blender 활성 물체 #ffa028과 섞이지 않게)
# 색·크기·말은 hud_style.py 한곳에(기준 문서 docs/design_system.md)
NEW_DOT = BRAND                        # 접힌 동안 새 안내(사용자와 정한 주황 점)

# 글꼴: Pretendard(SIL OFL 1.1, 고치지 않고 그대로 넣음). 라틴 글자가 Blender 화면 글꼴 Inter를 바탕으로 해서 둘이 어울리고,
# 굵기가 여럿이라 이름표만 굵게 쓸 수 있다(Blender 5.2에 든 한글 글꼴 Noto Sans CJK는 Regular 하나뿐). 사이드바는 Blender 글꼴 그대로.
FONT_DIR = Path(__file__).parent / "fonts"
FONT_FILES = {"body": FONT_DIR / "Pretendard-Regular.otf", "strong": FONT_DIR / "Pretendard-SemiBold.otf"}
_fonts = {"body": 0, "strong": 0}  # blf 글꼴 번호(0 = Blender 기본)


def use_fonts(files: dict) -> None:
    """대화창 글꼴을 바꾼다(없는 파일·못 읽는 파일은 Blender 기본 글꼴). 시안 비교에서도 쓴다."""
    for kind in _fonts:
        path = files.get(kind)
        fid = blf.load(str(path)) if path and Path(path).exists() else -1
        _fonts[kind] = 0 if fid == -1 else fid

MAX_SHARE = 0.25  # 대화창 높이 한도(3D 화면 높이에 대한 비율, UX 2차 평가)
MAX_HEIGHT = 160  # 대화창 높이 한도(배율 1 픽셀, UX 2차 평가). 경로 줄 한 줄 + 지시 두 줄이 꼭 든다
ONE_LINE_BELOW = 600  # 3D 화면 높이가 이보다 낮으면 지시를 한 줄만
_ui = {"folded": False, "auto_folded": False, "hover": None, "opened": False, "unseen": False, "since": 0.0, "pose": None, "buttons": [],
       "detail": False, "detail_at": None, "detail_box": None,
       "detail_faded": False, "dialog_box": None, "flash": None, "narrow": False, "side": False, "side_buttons": [], "ops_open": None, "detail_page": 0, "enter_key": None, "enter_at": 0.0}  # buttons: [(창 좌표 x0, y0, x1, y1, 할 일)]

# --- 접힌 동그라미 옆 캐릭터 ---
# 평소엔 가만히 앉아 가끔 눈만 깜빡인다. 접힌 동안 새 안내가 오면 HOPS번 뛰고, 그래도 안 보면 졸며 생각 풍선을 띄운다
# (2026-11-26 사용자: "볼때까지 3-5번 정도 뛰고 ... 안봤다면 졸고 있으면서 말풍선 생각모양으로"). 주황 점은 펼칠 때까지 남는다.
HOPS, HOP_SECONDS = 4, 0.5
BLINK_EVERY, BLINK_SECONDS = S.BLINK_EVERY, S.BLINK_SECONDS
DOZE_TEXT = "...아직 안 보셨어요..."
FLASH_SECONDS = 3.0  # '네'를 누른 뒤 경로 줄에 초록 '✓ 앞 단계 완료'를 보이는 시간(GPT 평가: ✓는 확인 뒤에)
BUDDY = S.BUDDY  # (x, y, w, h, 색) 14칸 격자, y는 위에서부터(바깥 앱도 같은 그림을 그려서 hud_style에 둠)


def buddy_pose(now: float) -> tuple[int, str]:
    """(뛰는 높이 칸, 눈: open·shut·doze). 그림이 바뀌는 때만 달라지는 값이라 다시 그리기 판단에도 쓴다."""
    if _ui["unseen"]:
        t = now - _ui["since"]
        if t < HOPS * HOP_SECONDS:
            phase = (t % HOP_SECONDS) / HOP_SECONDS
            return round(3 * math.sin(math.pi * phase)), "open"
        return 0, "doze"
    return 0, "shut" if now % BLINK_EVERY < BLINK_SECONDS else "open"


# --- 가리키기(시안 D+): 누를 곳이 화면에 있는 조작이면 캐릭터가 그 곁에 가서 "왜"를 한 줄로 말한다 ---
# 무엇을 할지는 대화창에, 왜인지는 캐릭터 말풍선에(같은 말을 두 번 하지 않는다, UX 검토). 키 조작은 가리킬 곳이 없어 가만히 있다.
# 단추 자리는 spotlight가 찾는다(파이썬으로 그린 단추만). 속성 창의 탭은 탭 목록과 줄 간격으로 그 탭 하나의 자리를 셈한다.
# 메뉴 길이 여러 단계면 처음 누를 곳(헤더 메뉴)을 가리킨다. 펼친 메뉴 안은 파이썬에 자리가 오지 않아(창 밖 임시 지역),
# 마지막 조작 이름이 있으면 spotlight가 그 항목을 메뉴 안에서 골라진 줄처럼 밝혀 준다.
POINT = {  # 메뉴 길 앞부분 → (먼저 열 속성 창 탭 또는 None, spotlight 표적)
    "Properties > Modifiers > Add Modifier": ("MODIFIER", {"operator": "wm.call_menu"}),
    "Properties > Material > Material Slots > Add Material Slot": ("MATERIAL", {"operator": "object.material_slot_add"}),
    "Properties > Material > Material Slots > Remove Material Slot": ("MATERIAL", {"operator": "object.material_slot_remove"}),
    "Properties > Material > Assign": ("MATERIAL", {"operator": "object.material_slot_assign"}),
    "Properties > Material > New": ("MATERIAL", {"panel": "EEVEE_MATERIAL_PT_context_material"}),
    "Properties > 전구 탭 > Power": ("DATA", {"prop": "energy"}),
    # 3D 화면 헤더 메뉴(VIEW3D_MT_editor_menus가 모드마다 그리는 이름, Blender 5.2.5 space_view3d.py)
    "Object > ": (None, {"menu": "VIEW3D_MT_object"}),
    "Add > ": (None, {"menu": ["VIEW3D_MT_add", "VIEW3D_MT_mesh_add"]}),
    "View > ": (None, {"menu": "VIEW3D_MT_view"}),
    "Select > ": (None, {"menu": ["VIEW3D_MT_select_object", "VIEW3D_MT_select_edit_mesh"]}),
    "Mesh > ": (None, {"menu": "VIEW3D_MT_edit_mesh"}),
    "Edge > ": (None, {"menu": "VIEW3D_MT_edit_mesh_edges"}),
    "Face > ": (None, {"menu": "VIEW3D_MT_edit_mesh_faces"}),
}
MODE_POINT = (None, {"operator": "object.mode_set"})  # Tab 조작: 헤더 왼쪽 모드 드롭다운
# 1·2·3 점·선·면 고르기: 헤더의 세 버튼은 C가 그려서 spotlight가 못 찾는다. 바로 왼쪽의 모드 드롭다운을 찾고
# 그 오른쪽으로 버튼 하나 폭(위젯 높이)씩 옮긴다(11-30 사용자 Mac 화면: 드롭다운 끝 → 0.35칸 → 버튼 1칸 간격).
# 메뉴 길 끝 항목 -> 그 줄을 그리는 조작(감지에 '방금 조작'이 없는 단계도 펼친 메뉴 안을 밝히게, 11-30 사용자 "대다수는 안 나오는 듯").
# 이름은 Blender 5.2.5 space_view3d.py가 그 메뉴에 그리는 조작. 메뉴 안 아래 메뉴(Navigation 등)는 펼친 뒤 그 줄을 밝힌다.
MENU_FINAL = {
    "Object > Transform > Move": "transform.translate", "Object > Transform > Rotate": "transform.rotate",
    "Object > Transform > Scale": "transform.resize",
    "Add > Mesh > Cube": "mesh.primitive_cube_add", "Add > Mesh > Cylinder": "mesh.primitive_cylinder_add",
    "Add > Mesh > UV Sphere": "mesh.primitive_uv_sphere_add", "Add > Mesh > Torus": "mesh.primitive_torus_add",
    "Add > Mesh > Plane": "mesh.primitive_plane_add", "Add > Mesh > Cone": "mesh.primitive_cone_add",
    "View > Frame Selected": "view3d.view_selected", "View > Cameras > Active Camera": "view3d.view_camera",
    "View > Align View > Align Active Camera to View": "view3d.camera_to_view",
    "View > Viewpoint > Front": "view3d.view_axis",
    "View > Viewpoint > Right": "view3d.view_axis",
    "View > Viewpoint > Top": "view3d.view_axis",
    "View > Perspective/Orthographic": "view3d.view_persportho",
}
# Mac(넘버패드 없음)에서 넘버패드 단축키 단계를 메뉴 경로로 함께 안내·강조할 때 쓰는 대응표
NUMPAD_MENUS = {
    "ctrl+alt+0": "View > Align View > Align Active Camera to View",
    "0": "View > Cameras > Active Camera",
    "1": "View > Viewpoint > Front",
    "3": "View > Viewpoint > Right",
    "7": "View > Viewpoint > Top",
    "5": "View > Perspective/Orthographic",
    ".": "View > Frame Selected",
}
NUMPAD_KEY_RE = re.compile(r"(?:(?:Ctrl|⌘)\s*\+\s*Alt\s*\+\s*)?(?:넘버패드|숫자패드)\s*([01357.])")
# 이름표에 넣지 않는 것: Navigation의 Orbit·Pan 줄은 operator_enum이 그려 spotlight가 표시하지 못하고(Orbit은 다른 줄이
# 밝혀짐), Zoom In·Out은 같은 view3d.zoom이라 두 줄이 같이 밝혀진다(따로 리뷰 11-30, space_view3d.py 5.2.5).
SELECT_ORDER = ("점", "선", "면")
SELECT_KEYS = {"1": 0, "2": 1, "3": 2}
SELECT_TEXT_HINTS = (("1", "점 고르기", 0), ("2", "선 고르기", 1), ("3", "면 고르기", 2))
SELECT_GAP = 0.35
TAB_SAY = {"MODIFIER": "먼저 이 렌치 탭", "MATERIAL": "먼저 이 빨간 공 탭", "DATA": "먼저 이 초록 전구 탭"}  # 대화창이 무엇을 말하니 대상만
# 속성 창 탭 줄의 차례(Blender 5.2.5 buttons_context.cc). None은 묶음 사이 틈. 없는 탭은 빠지고, 빈 묶음의 틈도 빠진다.
TAB_ORDER = ("TOOL", None, "RENDER", "OUTPUT", "VIEW_LAYER", "SCENE", "WORLD", None, "COLLECTION", None,
             "OBJECT", "MODIFIER", "SHADERFX", "PARTICLES", "PHYSICS", "CONSTRAINT", "DATA", "BONE", "BONE_CONSTRAINT",
             "MATERIAL", None, "TEXTURE")
TAB_PITCH, TAB_GAP, TAB_TOP = 1.4, 0.35, 0.38  # 탭 한 칸·묶음 틈·위 여백(UI 단위 20×ui_scale). Xvfb 5.2.5 화면에서 잼(11-30)
RELOCATE_SECONDS = 3.0  # 표적을 못 찾았으면(아직 안 그려졌거나 접힌 패널) 이만큼마다 다시 찾는다(찾을 때마다 화면을 세 번 다시 그림)
_point = {"want": None, "since": 0.0, "menu_was_open": False}  # want: None | ("tab", 탭) | ("target", 메뉴 길)


def numpad_menu_for(keys: str | None, menu: str | None = None) -> str | None:
    """넘버패드 단축키 조작이면 대응하는 Blender 메뉴 경로를 돌려준다(이미 메뉴가 있으면 그것을 우선)."""
    if not keys:
        return None
    m = NUMPAD_KEY_RE.search(keys)
    if not m:
        return None
    if menu and menu != "없음" and any(menu.startswith(k) for k in POINT):
        return menu
    token = m.group(1)
    if token == "0" and ("Alt" in keys or "alt" in keys):
        return NUMPAD_MENUS["ctrl+alt+0"]
    return NUMPAD_MENUS.get(token)


def mac_numpad_note(op: dict | None, platform: str | None = None) -> str | None:
    """Mac(넘버패드 없음)에서 넘버패드 단축키 단계이면 메뉴 경로 안내 한 줄을 만든다."""
    if not op or (platform or sys.platform) != "darwin":
        return None
    menu = numpad_menu_for(op.get("keys"), op.get("menu"))
    if not menu:
        return None
    return f"Mac(넘버패드 없음): {shown_text(f'[[{menu}]]')} 메뉴로 할 수 있어요."


def _select_index_for(op: dict, current_select_mode: str | None = None) -> int | None:
    """단계에 선택 모드 전환(1·2·3 키)이 있으면 왼쪽 위 해당 선택 모드 버튼 번호(0=점, 1=선, 2=면).
    단, '고르기 방식' 자체가 목표가 아닌 단계(예: 3번으로 바꾼 뒤 3D 윗면 고르기)에서 이미 해당 선택 모드이면
    None을 반환해 다음 대상(예: 3D 면 가리키기)으로 이어지게 한다."""
    mode = next((v for kind, v in op.get("detect") or () if kind == "고르기 방식"), None)
    if mode in SELECT_ORDER:
        return SELECT_ORDER.index(mode)
    keys = (op.get("keys") or "").strip()
    if keys in SELECT_KEYS:
        idx = SELECT_KEYS[keys]
        if current_select_mode == SELECT_ORDER[idx] and op.get("detect"):
            return None
        return idx
    text = f"{op.get('short') or ''} {op.get('what') or ''}"
    for key_ch, phrase, idx in SELECT_TEXT_HINTS:
        if phrase in text and key_ch in text and current_select_mode != SELECT_ORDER[idx]:
            return idx
    return None


def point_for(op: dict | None, select_mode: str | None = None) -> tuple[str | None, dict] | None:
    """조작 하나의 (먼저 열 탭, 표적). 메뉴 길이 POINT의 앞부분과 맞거나, Tab/1·2·3/넘버패드 조작일 때."""
    if not op:
        return None
    menu = op.get("menu") or ""
    if menu.startswith("View > Navigation > "):  # 마우스 끌기·휠 조작은 View 메뉴를 가리키지 않는다
        return None
    if not menu or menu == "없음":
        menu = numpad_menu_for(op.get("keys")) or ""
    found = next((v for k, v in POINT.items() if menu.startswith(k)), None)
    if found is None and (op.get("keys") or "").strip() == "Tab":
        return MODE_POINT
    sel_idx = _select_index_for(op, select_mode)
    if found is None and sel_idx is not None:
        return None, {**MODE_POINT[1], "select": sel_idx}
    # 메뉴 단계라도 먼저 선택 모드 전환(1·2·3)이 필요하고 아직 그 모드가 아니면 선택 모드 버튼을 먼저 가리킨다
    if sel_idx is not None and select_mode is not None and select_mode != SELECT_ORDER[sel_idx]:
        return None, {**MODE_POINT[1], "select": sel_idx}
    last = next((v for kind, v in op.get("detect") or () if kind == "방금 조작"), None) or MENU_FINAL.get(menu)
    if found and found[0] is None and "menu" in found[1]:
        target = dict(found[1])
        parts = [part.strip() for part in menu.split(">") if part.strip()]
        if len(parts) >= 2:
            target["menu_path"] = parts
        if last:  # 펼친 메뉴 안에서는 마지막 항목을 밝힌다
            target["operator"] = last if isinstance(last, str) else last[0]
        found = (None, target)
    return found


def select_box(box, which: int, unit: float) -> tuple[int, int, int, int]:
    """모드 드롭다운 네모(spotlight가 위젯 1/4씩 넓힌 것) -> 그 오른쪽 점·선·면 버튼 가운데 which번째."""
    x, y, w, h = box
    right = x + w - unit // 4
    return int(right + SELECT_GAP * unit + which * unit), int(y), int(unit), int(h)


_tabs_seen: dict[int, set[str]] = {}  # space pointer -> tabs, read outside drawing


def _available_tabs(space) -> set[str]:
    """이 속성 창에 지금 있는 탭들. 없는 이름을 넣으면 Blender가 오류 글에 있는 탭을 모두 적어 준다."""
    key = space.as_pointer()
    try:
        space.context = "__NONE__"
    except TypeError as error:
        _tabs_seen[key] = set(re.findall(r"'([A-Z_]+)'", str(error).rsplit("not found in", 1)[-1]))
    except AttributeError:  # a draw callback may not write at all: use what the last tick read
        pass
    return _tabs_seen.get(key, set())


def tab_box(props, tab: str) -> tuple[int, int, int, int] | None:
    """속성 창 탭 줄에서 탭 하나의 자리(창 픽셀, 왼쪽 아래 원점). 탭 줄이 없거나 그 탭이 없으면 None."""
    nav = props and next((r for r in props.regions if r.type == "NAVIGATION_BAR" and r.width > 1), None)
    tabs = nav and _available_tabs(props.spaces.active)
    if not tabs or tab not in tabs:
        return None
    unit = 20 * bpy.context.preferences.system.ui_scale
    y, gap = TAB_TOP * unit, False
    for name in TAB_ORDER:
        if name is None:
            gap = gap or y > TAB_TOP * unit
            continue
        if name not in tabs:
            continue
        y += TAB_GAP * unit if gap else 0
        gap = False
        if name == tab:
            top = nav.y + nav.height - y
            h = TAB_PITCH * unit
            return (nav.x, round(top - h), nav.width, round(h)) if top - h >= nav.y else None
        y += TAB_PITCH * unit
    return None


def _properties(context):
    """첫 속성 창(타이머 안에서는 context.window가 비어 있을 수 있어 창 목록에서 찾는다)."""
    return next((a for w in context.window_manager.windows for a in w.screen.areas if a.type == "PROPERTIES"), None)


def _current_select_mode(context) -> str | None:
    if getattr(context, "mode", None) != "EDIT_MESH":
        return None
    ts = getattr(context, "tool_settings", None)
    flags = getattr(ts, "mesh_select_mode", None)
    if not flags:
        return None
    on = [name for name, flag in zip(SELECT_ORDER, flags, strict=True) if flag]
    return on[0] if len(on) == 1 else None


def update_pointing(context) -> None:
    """지금 조작에 맞춰 가리킬 것을 고른다(tick에서). 바뀔 때나 팝업 메뉴가 닫힌 직후 spotlight를 다시 켠다."""
    op = None if _progress is None or _progress.asking or _ui["folded"] else _progress.operation
    sel_mode = _current_select_mode(context)
    point, props = point_for(op, sel_mode), _properties(context)
    if point is None or (point[0] and props is None):
        want = None
    elif point[0] and props.spaces.active.context != point[0]:
        want = ("tab", point[0])
    else:
        want = ("target", json.dumps(point[1], sort_keys=True, ensure_ascii=False))
    if want and want[0] == "tab":
        _available_tabs(props.spaces.active)  # read here, in the tick: the frame is drawn where writing is not allowed
    now = time.monotonic()
    menu_open = bool(spotlight.menu_status(now))
    menu_just_closed = _point["menu_was_open"] and not menu_open
    _point["menu_was_open"] = menu_open
    if want != _point["want"]:
        _point.update(want=want, since=now)
        if want and want[0] == "target":
            spotlight.show(point[1])
        else:
            spotlight.hide()
        redraw(context)
        if props:
            props.tag_redraw()
    elif menu_just_closed and want and want[0] == "target":
        # 팝업 메뉴가 닫히면 이전 주황 테두리 위치를 다시 계산한다
        _point["since"] = now
        spotlight.show(point[1])
    elif want and want[0] == "target" and not menu_open and not spotlight.found() and now - _point["since"] > RELOCATE_SECONDS:
        _point["since"] = now
        spotlight.show(point[1])


def release_pointing() -> None:
    """도우미 창이 잠시 spotlight를 빌려 쓴 뒤: 다음 tick에 지금 조작의 표적을 다시 켜게 한다."""
    _point["want"] = None


def _pointer_anchor(context):
    """가리키는 곳(창 좌표 x, y, w, h)과 할 말."""
    want = _point["want"]
    if want is None:
        return None
    sel_mode = _current_select_mode(context)
    point = point_for(_progress.operation if _progress else None, sel_mode)
    if want[0] == "target" and (point is None or spotlight.status()["target"] != point[1]):
        return None  # 도우미 창이 다른 곳을 가리키는 동안은 캐릭터가 그 곁에 서지 않는다
    if want[0] == "tab":
        props = _properties(context)
        box = tab_box(props, want[1])
        return (*box, TAB_SAY[want[1]]) if box else None
    boxes = list(spotlight.found().values())
    if not (boxes and _progress and _progress.operation):
        return None
    box = boxes[0]
    target = spotlight.status().get("target") or {}
    if "select" in target:
        box = select_box(box, target["select"], spotlight._widget_height())
    return (*box, _progress.operation.get("why") or "")


def _draw_pointer(context, region, left, right, bottom, scale):
    """캐릭터를 3D 화면 안, 가리키는 곳에 가장 가까운 자리에 세우고 말풍선을 단다."""
    anchor = _pointer_anchor(context)
    if anchor is None:
        return
    ax, ay, aw, ah, say = anchor
    px = 3 * scale
    cw = 14 * px
    tx, ty = ax + aw / 2 - region.x, ay + ah / 2 - region.y  # 이 화면 좌표로
    x = min(max(tx - cw / 2, left + 10 * scale), region.width - right - cw - 6 * scale)
    gizmo = x > region.width - right - 160 * scale  # 오른쪽 위 보기 기즈모·단추 줄을 피한다
    y = min(max(ty - cw / 2, bottom + 150 * scale), region.height - cw - (260 if gizmo else 60) * scale)
    _draw_buddy(x, y, px, (0, "open"), scale)
    if not say:
        return
    size = 13 * scale
    w = _width(say, size) + 20 * scale
    h = size + 14 * scale
    bx = x + cw - w if x + cw - w > left else x  # 오른쪽 끝이면 말풍선을 왼쪽으로
    by = y + cw + 8 * scale
    _glass(bx, by, w, h, 8 * scale)
    _rounded(bx, by, 3 * scale, h, 0, BRAND, 1)  # 대화창과 같은 왼쪽 주황 막대
    _text(bx + 10 * scale, by + 7 * scale, say, size, TEXT)


def draw_tab_frame():
    """속성 창 탭 줄 둘레 테두리(탭을 먼저 눌러야 할 때)."""
    want = _point["want"]
    region = bpy.context.region
    if OUTSIDE["on"] or not want or want[0] != "tab" or region is None or region.type != "NAVIGATION_BAR":
        return
    box = tab_box(bpy.context.area, want[1])
    if box:
        spotlight._frame(box[0] - region.x + 2, box[1] - region.y, box[2] - 4, box[3])


def _draw_buddy(x, y, px, pose, scale):
    """14×14 격자 캐릭터. (x, y)는 왼쪽 아래, px는 칸 하나의 크기."""
    hop, eyes = pose
    y += hop * px
    for gx, gy, gw, gh, color in BUDDY:
        _rounded(x + gx * px, y + (14 - gy - gh) * px, gw * px, gh * px, 0, color, 1)
    eye_h = px if eyes == "open" else px * 0.35
    for gx in (5, 8):
        _rounded(x + gx * px, y + (14 - 4) * px, px, eye_h, 0, EYE, 1)
    if eyes == "doze":  # 생각 풍선: 작은 동그라미 둘 + 글 풍선
        _rounded(x + 12 * px, y + 14 * px, 2 * px, 2 * px, px, BUDDY_SHINE, 4)
        _rounded(x + 14 * px, y + 16.5 * px, 3 * px, 3 * px, 1.5 * px, BUDDY_SHINE, 4)
        size = 12 * scale
        w = _width(DOZE_TEXT, size) + 20 * scale
        bx, by = x + 6 * px - w / 2, y + 20 * px
        _glass(bx, by, w, size + 14 * scale, 10 * scale)
        _text(bx + 10 * scale, by + 7 * scale, DOZE_TEXT, size, TEXT)


def _rounded(x, y, w, h, r, color, segments=6):
    """둥근 네모(삼각형 부채꼴 하나)."""
    r = min(r, w / 2, h / 2)
    color = (*color[:3], color[3] * _alpha[0])
    pts = [(x + w / 2, y + h / 2)]
    for cx, cy, start in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0), (x + r, y + h - r, 90), (x + r, y + r, 180)):
        for i in range(segments + 1):
            a = math.radians(start + 90 * i / segments)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    pts.append(pts[1])
    shader = gpu.shader.from_builtin("UNIFORM_COLOR")
    shader.uniform_float("color", color)
    gpu.state.blend_set("ALPHA")  # 글자(blf)를 그리고 나면 섞기가 꺼져 있어 매번 켠다
    batch_for_shader(shader, "TRI_FAN", {"pos": pts}).draw(shader)


def _glass(x, y, w, h, r):
    _rounded(x - 1, y - 1, w + 2, h + 2, r + 1, EDGE)
    _rounded(x, y, w, h, r, GLASS)


def _width(text, size, kind="body"):
    fid = _fonts[kind]
    blf.size(fid, size)
    return blf.dimensions(fid, text)[0]


_ink: dict = {"off": (0, 0), "rects": []}  # 이번에 그린 글 자리(창 좌표). 시험이 글이 카드 밖으로 나갔는지 본다


def _text(x, y, text, size, color, kind="body"):
    fid = _fonts[kind]
    blf.size(fid, size)
    blf.color(fid, *color[:3], color[3] * _alpha[0])
    blf.position(fid, x, y, 0)
    blf.draw(fid, text)
    w, h = blf.dimensions(fid, text)
    ox, oy = _ink["off"]
    _ink["rects"].append((ox + x, oy + y - size * 0.25, ox + x + w, oy + y + h, text))
    return w


def dialog_view() -> dict:
    """대화창에 보일 것(그리기와 시험이 같이 씀): 이름표, 본문 줄, 단추들.

    UX 검토(/mnt/project-files/v2/followalong/ux_review_20261126.md)를 따라: 진행 숫자는 단계 하나만, 긴 설명은 창을 늘리지 않고
    [자세히]로 사이드바에 연다(창 안 스크롤은 휠 확대와 부딪쳐 쓰지 않음)."""
    head, body, foot = card_lines()
    p = _progress
    if p.complete:
        buttons = [(S.BACK, "back")]
    elif p.asking:
        buttons = [(S.BACK, "back"), (STAY, "no"), (S.YES if p.index + 1 < len(p.steps) else S.YES_LAST, "yes")]
    else:
        buttons = [(S.BACK, "back"), (S.NEXT, "next")]
    buttons.append((S.DETAIL_CLOSE if _ui["detail"] or _ui["side"] else S.DETAIL, "detail"))
    op = p.operation
    # 대화창에는 두 줄 안에 끝나는 짧은 지시(과정 파일의 '지시')만. 긴 안내는 [자세히] 카드 맨 위에 그대로(UX 2차 평가 4)
    lines = [shown_text(op["short"])] if op is not None and not p.asking and op.get("short") else list(body)
    if op is not None and not p.asking and not p.complete:
        note = mac_numpad_note(op)
        if note and note not in lines:
            lines = [*lines, note]
    return {"name": p.step["name"], "lines": lines, "buttons": buttons, "section": p.step["section"],
            "count": f"{p.index + 1} / {len(p.steps)}",
            "bar": progress_cells()}


def progress_cells() -> list[list[tuple[str, float]]]:
    """아래 진행 막대: 구간마다 단계 칸 목록, 칸은 (상태, 채움). 상태는 done·now·next, 지금 칸의 채움은 마친 조작의 비율(그리기는 지금 칸을 통째로 칠한다).
    (11-26 사용자: "단순히 바가 차는거 말고 뭔가 구분이 있으면") 구간 사이는 넓게 띄우고 지금 구간은 칸을 두껍게 그린다."""
    p = _progress
    groups: list[list[tuple[str, float]]] = []
    last = None
    for i, step in enumerate(p.steps):
        if step["section"] != last:
            groups.append([])
            last = step["section"]
        if p.complete or i < p.index:
            groups[-1].append(("done", 1.0))
        elif i == p.index:
            groups[-1].append(("now", min(p.op, len(step["ops"])) / (len(step["ops"]) + 1)))
        else:
            groups[-1].append(("next", 0.0))
    return groups


def _overlap(area, prefs) -> tuple[float, float, float]:
    """3D 화면 위에 겹쳐 그려지는 왼쪽 도구 막대·오른쪽 사이드바의 폭(겹쳐 그리기 설정일 때만 가린다)과
    아래 애셋 선반(조각·칠하기 작업 공간의 붓 줄, 늘 겹쳐 그려짐)의 높이."""
    left = right = bottom = 0.0
    for r in area.regions:
        if r.width <= 1 or r.height <= 1:
            continue
        if r.type in ("ASSET_SHELF", "ASSET_SHELF_HEADER"):
            bottom += r.height
        elif prefs.system.use_region_overlap and r.type == "TOOLS":
            left = r.width
        elif prefs.system.use_region_overlap and r.type == "UI":
            right = r.width
    return left, right, bottom


def draw_card():
    if _progress is None or OUTSIDE["on"]:
        return
    context = bpy.context
    if context.area != host_area(context.screen):
        return
    region = context.region
    scale = context.preferences.system.ui_scale
    # 단추 자리는 대화창을 띄운 이 화면 것만 남긴다. 안 지우면 바꾼 작업 공간에서 보이지 않는 옛 단추 자리를
    # 누를 때 그 단추가 눌린다(11-26 대화창 누르기 검사에서 찾음)
    _ui["buttons"] = []
    _ink["off"], _ink["rects"] = (region.x, region.y), []
    _ui["dialog_box"] = _ui["detail_box"] = None
    if _ui["side"] and context.area.type == "VIEW_3D" and not context.space_data.show_region_ui:  # 사용자가 N으로 사이드바를 닫음
        _ui["side"], _ui["side_buttons"], _ui["folded"], _ui["opened"] = False, [], False, True
    left, right, bottom = _overlap(context.area, context.preferences)
    size = room_class(region.width - left - right, region.height - bottom, scale)
    _ui["narrow"] = context.area.type == "VIEW_3D" and (region.width - left - right < NARROW_W * scale or region.height - bottom < NARROW_H * scale)
    if size != "tiny":
        _ui["opened"] = False  # 펼침 고집은 아주 좁은 화면에서 사용자가 펼쳤을 때만 남긴다
    gpu.state.blend_set("ALPHA")
    auto = size == "tiny" and not _ui["opened"]
    if auto != _ui["auto_folded"]:
        _ui["auto_folded"] = auto
        for a in context.screen.areas:  # 머리줄 단추 보이기가 바뀐다
            if a.type == "VIEW_3D":
                a.tag_redraw()
    if _ui["folded"] or auto:
        _draw_folded(region, right, bottom, scale)
    else:
        objects = _object_rects(context, region)
        box = _draw_dialog(region, left, right, bottom, scale, compact=size != "full", objects=objects)
        if _ui["detail"]:
            _draw_detail(context, region, left, right, bottom, box, scale)
        elif context.area.type == "VIEW_3D":
            _draw_pointer(context, region, left, right, bottom, scale)
    gpu.state.blend_set("NONE")


def _enter() -> float:
    """지금 조작이 바뀐 뒤 S.ENTER_SECONDS 동안 0→1(감속 곡선). 바뀐 것을 알아채게 하는 짧은 움직임(design_system.md 10절)."""
    p = _progress
    key = (p.index, p.op, p.asking, p.complete)
    now = time.monotonic()
    if key != _ui["enter_key"]:
        first = _ui["enter_key"] is None
        _ui["enter_key"], _ui["enter_at"] = key, (now - S.ENTER_SECONDS if first else now)
        if not first:
            _redraw_for(S.ENTER_SECONDS)
    t = min(1.0, (now - _ui["enter_at"]) / S.ENTER_SECONDS)
    return 1 - (1 - t) ** 3


def _redraw_for(seconds: float) -> None:
    """움직이는 동안 화면을 자주 다시 그린다(평소 tick은 0.2초라 움직임에는 거칠다)."""
    end = time.monotonic() + seconds + 0.05

    def again():
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                if area.type in HOST_TYPES:
                    area.tag_redraw()
        return 1 / 60 if time.monotonic() < end else None

    bpy.app.timers.register(again, first_interval=1 / 60)


def _cut(line: str, tail: str, width: float, size: float) -> str:
    """줄 끝에 tail을 붙여도 width 안에 들도록 줄을 줄인다."""
    line = line.rstrip()
    while line and _width(line + tail, size) > width:
        line = line[:-1]
    return line.rstrip() + tail


def room_class(width: float, height: float, scale: float) -> str:
    """3D 화면 빈 곳의 크기 갈래(11-26 작업 공간 조사: Layout 1516×898 ~ Scripting 558×338).
    full: 두 줄까지 / small: 한 줄 / tiny: 접힌 채 시작(사용자가 펼치면 펼친 채로)."""
    if width < 500 * scale or height < 300 * scale:
        return "tiny"
    if width < 800 * scale or height < 500 * scale:
        return "small"
    return "full"


def _draw_folded(region, right, bottom, scale):
    """접힌 모습: 오른쪽 아래 동그라미 하나. 새 안내가 왔으면 주황 점."""
    d = 46 * scale
    x = region.width - right - d - 20 * scale
    y = bottom + 20 * scale
    _rounded(x - 1, y - 1, d + 2, d + 2, d / 2 + 1, EDGE, 10)
    _rounded(x, y, d, d, d / 2, GLASS, 10)
    _rounded(x + d * 0.2, y + d - 3 * scale, d * 0.6, 3 * scale, 0, BRAND, 1)  # 주황 윗선(대화창의 주황 막대를 이어받음)
    w = _width(S.FOLDED, 13 * scale, "strong")
    _text(x + (d - w) / 2, y + d / 2 - 5 * scale, S.FOLDED, 13 * scale, TEXT, "strong")
    if _ui["unseen"]:
        _rounded(x + d - 12 * scale, y + d - 12 * scale, 12 * scale, 12 * scale, 6 * scale, NEW_DOT, 6)
    px = 3 * scale
    _draw_buddy(x - 14 * px - 8 * scale, y + 2 * scale, px, buddy_pose(time.monotonic()), scale)
    _ui["buttons"].append((region.x + x, region.y + y, region.x + x + d, region.y + y + d, "unfold"))


def _draw_dialog(region, left, right, bottom, scale, compact=False, objects=()):
    """작업 화면 위 안내 창(11-26 Sol·Gemini 평가 반영). 위에서 아래로:
    경로 줄(구간 › 단계, 오른쪽에 i/N·접기) 8 / 본문(지금 키는 키캡) 16 / 단추 줄(보조 왼쪽, 주 단추 하나 오른쪽) 12 / 가는 선 / 진행 막대.
    글자는 모두 한 세로선(tx)에서 시작하고, 오른쪽 끝(접기·주 단추·막대)은 rx 하나에 맞춘다."""
    view = dialog_view()
    pal = PAL
    room = region.width - left - right
    # 오른쪽 아래(접힌 동그라미 자리)는 펼쳐도 비워 둔다. 좁은 화면은 그 자리를 비우지 않고 양옆 12만 남긴다
    width = min(room - 2 * 90 * scale if compact is False else room - 2 * 12 * scale, 580 * scale)
    pad_x, pad_y = 16 * scale, 12 * scale
    size, small = 15 * scale, 12 * scale
    radius = 4 * scale
    key = _key_token()
    lines = wrap("\n".join(view["lines"]), width - 2 * pad_x - (12 * scale if key else 0), size, _fonts["body"])
    line_h = round(size * 1.55)
    button_h = round(28 * scale)
    path_row = round(small * 1.4)
    count = view["count"]
    name_text = S.CONFIRM.format(name=view["name"]) if _progress.asking else view["name"]
    flash = _ui["flash"]
    lead = S.DONE.format(name=flash[0]) if flash else view["section"]
    path_room = width - 2 * pad_x - 3 * scale - 12 * scale - 16 * scale - _width(count, small) - 8 * scale
    whole_path = _width(lead + "  ›  ", small) + _width(name_text, small, "strong") <= path_room
    name_lines = [name_text] if whole_path else wrap(name_text, path_room, small, _fonts["strong"])
    path_h = path_row * len(name_lines)
    bar_h = 4 * scale
    fixed = pad_y + path_h + 8 * scale + 12 * scale + button_h + 12 * scale + 1 + 8 * scale + bar_h + pad_y
    # UX 2차 평가 1: 창 높이는 3D 화면의 MAX_SHARE(25%)와 MAX_HEIGHT(160) 가운데 작은 것까지, 화면 높이가 ONE_LINE_BELOW(600) 미만이면 한 줄
    cap = min((region.height - bottom) * MAX_SHARE, MAX_HEIGHT * scale)
    most = 1 if region.height < ONE_LINE_BELOW * scale else max(1, int((cap - fixed) / line_h))
    if fixed + line_h > cap:  # 한 줄 창도 한도를 넘는 낮은 화면: 지시와 단추를 한 줄에 둔 띠
        return _draw_strip(region, left, room, bottom, width, view, key, scale, lines, cap)
    if len(lines) > most:  # 넘치는 뒤는 [자세히] 카드 맨 위에 있다
        lines = lines[:most - 1] + [_cut(lines[most - 1], " …", width - 2 * pad_x - 3 * scale - (12 * scale if key else 0), size)]  # 띠·키캡 몫까지(11-26 Mac: …가 테두리에 닿음)
    height = round(fixed + line_h * len(lines))
    x = round(left + (room - width) / 2)
    y = round(max(4 * scale, min(bottom + 22 * scale, region.height - height - 8 * scale)))  # 낮은 화면은 애셋 선반 위로 겹쳐서라도 안에
    if objects and _covered((x, y, width, height), objects) > 0:  # 물체를 덮으면 낮은 띠로(덜 덮을 때만)
        strip_h = _strip_height(_strip_rows(lines, cap, scale), scale)
        strip_y = round(max(4 * scale, min(bottom + 12 * scale, region.height - strip_h - 4 * scale)))
        if _covered((x, strip_y, width, strip_h), objects) < _covered((x, y, width, height), objects):
            return _draw_strip(region, left, room, bottom, width, view, key, scale, lines, cap)
    _hud_box(x, y, width, height, scale)
    tx, rx = x + pad_x + 3 * scale, x + width - pad_x
    top = y + height - pad_y

    # 경로 줄: 구간 › 단계 ('네' 바로 뒤 잠깐은 구간 자리에 초록 '✓ 앞 단계 완료'), 오른쪽에 i/N과 [접기]('–')
    py = top - path_row  # 첫 줄(오른쪽에 i/N·접기)
    base = _baseline(py, path_row, small)
    name_color = PATH_NOW
    if whole_path:
        cx = tx + _text(tx, base, lead, small, DONE_GREEN if flash else PATH_DIM, "strong" if flash else "body")
        cx += _text(cx, base, "  ›  ", small, PATH_DIM)
        _text(cx, base, name_text, small, name_color, "strong")
    else:  # 좁으면 구간 이름은 빼고(진행 막대가 구간을 보임) 단계 이름을 줄 바꿈
        for i, line in enumerate(name_lines):
            _text(tx, _baseline(py - i * path_row, path_row, small), line, small, name_color, "strong")
    fold_w = 12 * scale  # 창 최소화처럼 '–' 하나, 올리면 "구석으로 접기"(11-26 사용자 OK)
    hover = _ui["hover"] == "fold"
    _rounded(rx - fold_w, py + path_row / 2 - 0.75 * scale, fold_w, 1.5 * scale, 0, TEXT if hover else QUIET, 1)
    mid = py + path_row / 2  # 누를 자리 28×28(두 평가)
    hit = (rx - fold_w - 8 * scale, mid - 14 * scale, rx + 8 * scale, mid + 14 * scale)
    _ui["buttons"].append((region.x + hit[0], region.y + hit[1], region.x + hit[2], region.y + hit[3], "fold"))
    if hover:
        tip = S.FOLD_TIP
        tw, th = _width(tip, small) + 16 * scale, round(22 * scale)
        tip_x, tip_y = min(rx - tw / 2, region.width - tw - 4 * scale), hit[3] + 6 * scale
        _rounded(tip_x, tip_y, tw, th, radius, EDGE)
        _rounded(tip_x + 1, tip_y + 1, tw - 2, th - 2, radius - 1, TIP_BG)
        _text(tip_x + 8 * scale, _baseline(tip_y, th, small), tip, small, TEXT)
    _text(rx - fold_w - 16 * scale - _width(count, small), base, count, small, PATH_DIM)

    cy = top - path_h - 8 * scale - size
    k = _enter()  # 조작이 바뀌면 새 지시가 아래에서 살짝 올라오며 나타난다
    _alpha[0] = k
    for line in lines:
        _draw_line(tx, cy - (1 - k) * S.ENTER_RISE * scale, line, key, size, scale, pal)
        cy -= line_h
    _alpha[0] = 1.0

    bar_y = y + pad_y
    sep_y = bar_y + bar_h + 8 * scale
    _rounded(tx, sep_y, rx - tx, 1, 0, RULE, 1)
    _draw_buttons(region, view["buttons"], tx, sep_y + 1 + 12 * scale, rx, button_h, small + 1 * scale, scale, pal)
    _draw_bar(view["bar"], tx, bar_y, rx - tx, bar_h, scale, pal)
    _ui["dialog_box"] = (region.x + x, region.y + y, region.x + x + width, region.y + y + height)
    return x, y, width, height


def _button_width(label, action, size, scale):
    """_draw_buttons가 그릴 단추 하나의 폭."""
    text = label.replace("◀", "").replace("▶", "").strip()
    kind = "strong" if action in PRIMARY else "body"
    arrow = round(size * 0.45)
    return round(_width(text, size, kind) + 2 * 14 * scale + (arrow + 7 * scale if action in ARROW else 0))


def _strip_rows(lines, cap, scale) -> int:
    """띠 모양에서 지시를 따로 둘 줄 수(2·1), 그마저 한도를 넘으면 0(지시와 단추를 한 줄에)."""
    line_h = round(15 * scale * 1.55)
    for n in (2, 1):
        if n <= max(1, len(lines)) and 52 * scale + n * line_h <= cap:
            return n
    return 0


def _strip_height(rows, scale) -> int:
    return round(52 * scale + rows * round(15 * scale * 1.55)) if rows else round(48 * scale)


def _draw_strip(region, left, room, bottom, width, view, key, scale, lines, cap):
    """띠 모양(낮은 화면, 또는 대화창이 물체를 덮을 때): 경로 줄을 빼고 지시를 끝까지 보인다(두 평가: 좁아도 지금 조작은 남긴다).
    높이가 되면 [지시 1~2줄] / [뒤로][자세히] … i/N [다음 ▶] –, 아니면 [지시 …][단추들] – 한 줄. 아래에 가는 진행 막대."""
    pad_x = 16 * scale
    size, small = 15 * scale, 12 * scale
    line_h = round(size * 1.55)
    button_h = round(28 * scale)
    buttons = view["buttons"]
    bsize = small + 1 * scale
    rows = _strip_rows(lines, cap, scale)
    total = sum(_button_width(lb, a, bsize, scale) for lb, a in buttons) + 8 * scale * (len(buttons) - 1)
    if not rows and width - 2 * pad_x - 3 * scale - 12 * scale - 28 * scale - total < STRIP_TEXT_MIN * scale:
        rows = 1  # 한 줄 띠에 지시가 몇 글자도 안 들면('…'만 남음, 11-26 Mac Scripting) 한도를 넘더라도 지시 줄을 따로 둔다
    height = _strip_height(rows, scale)
    x = round(left + (room - width) / 2)
    y = round(max(4 * scale, min(bottom + 12 * scale, region.height - height - 4 * scale)))
    _hud_box(x, y, width, height, scale)
    tx, rx = x + pad_x + 3 * scale, x + width - pad_x
    fold_w = 12 * scale
    by = y + 12 * scale
    end = rx - fold_w - 16 * scale
    if rows:
        _draw_buttons(region, buttons, tx, by, end, button_h, bsize, scale, PAL)
        primary = sum(_button_width(lb, a, bsize, scale) + 8 * scale for lb, a in buttons if a in RIGHT)
        count = view["count"]
        cx = end - primary - 4 * scale - _width(count, small)
        secondary = sum(_button_width(lb, a, bsize, scale) + 8 * scale for lb, a in buttons if a not in RIGHT)
        if cx > tx + secondary + 8 * scale:  # 단추와 겹치면 i/N은 뺀다(사이드바·자세히에 있다)
            _text(cx, _baseline(by, button_h, small), count, small, PATH_DIM)
        shown = lines[:rows]
        if len(lines) > rows:
            shown[-1] = _cut(shown[-1], " …", width - 2 * pad_x - 3 * scale - (12 * scale if key else 0), size)
        cy = by + button_h + 4 * scale + (rows - 1) * line_h
        for line in shown:
            _draw_line(tx, _baseline(cy, line_h, size), line, key if key and key in line else None, size, scale, PAL)
            cy -= line_h
    else:
        bx = end - total
        _draw_buttons(region, buttons, bx, by, end, button_h, bsize, scale, PAL)
        text_w = bx - 12 * scale - tx  # 지시 한 줄(남는 폭만큼, 넘치면 …. 나머지는 [자세히])
        line = " ".join(lines) if lines else view["name"]
        if _width(line, size) > text_w:
            line = _cut(line, " …", text_w, size)
        _draw_line(tx, _baseline(by, button_h, size), line, key if key and key in line else None, size, scale, PAL)
    hover = _ui["hover"] == "fold"  # 접기 '–'(단추 줄 오른쪽 끝)
    _rounded(rx - fold_w, by + button_h / 2 - 0.75 * scale, fold_w, 1.5 * scale, 0, TEXT if hover else QUIET, 1)
    _ui["buttons"].append((region.x + rx - fold_w - 8 * scale, region.y + by, region.x + rx + 8 * scale, region.y + by + button_h, "fold"))
    _draw_bar(view["bar"], tx, y + 5 * scale, rx - tx, 2 * scale, scale, PAL)
    _ui["dialog_box"] = (region.x + x, region.y + y, region.x + x + width, region.y + y + height)
    return x, y, width, height


def _hud_box(x, y, width, height, scale):
    """모든 따라 하기 면(대화창·띠·자세히 카드·사이드바 카드)의 상자: 그림자, 1px 테두리, 어두운 바탕, 왼쪽 주황 띠.
    (11-26 사용자: "디자인 통일성은 갖춰야지". Gemini의 '카드는 띠 없이' 제안은 그래서 받지 않음)"""
    radius = 4 * scale
    for i, a in enumerate(SHADOW_ALPHAS):  # 아래로 번지는 그림자(3D 화면과 떼어 보이게)
        d = (i + 1) * 3 * scale
        _rounded(x - d / 2, y - d * 1.4, width + d, height + d, radius + d / 2, (*SHADOW, a))
    _rounded(x, y, width, height, radius, EDGE)
    _rounded(x + 1, y + 1, width - 2, height - 2, radius - 1, GLASS)
    _rounded(x + 1, y + 1, 3 * scale, height - 2, 0, BRAND, 1)  # 왼쪽 주황 띠(사용자가 살리자고 함)


# --- [자세히] 카드 ---
# 사이드바·Blender 팝오버 대신 대화창과 같은 모양의 카드를 직접 그린다(11-26 사용자: 자세히 창에 주황 HUD 톤이 없음).
# 자리는 고정하지 않고 그릴 때마다 고른다: 대화창 바로 위(같은 폭·같은 정렬선) / 왼쪽 기둥 / 오른쪽 기둥 중
# 내용이 다 들어가고 고른 물체를 덜 가리는 곳. 화면 크기·사이드바·물체가 바뀌면 다시 고른다.

DETAIL_W = 360  # 기둥 자리 카드 폭(배율 1)
FOLD_OPS_OVER = 2  # 조작이 이보다 많으면 지금 조작 한 줄만 보인다
UNDO_HINT = "잘못 눌렀으면 Ctrl + Z로 하나씩 되돌려요."  # Mac에서는 shown_text가 Cmd로 바꾼다
NARROW_W, NARROW_H = 480, 340  # 3D 화면이 이보다 좁거나 낮으면 카드 대신 사이드바(N) '도우미' 탭을 연다(Gemini 평가)
OBJECT_MARGIN = 12  # 고른 물체 상자 둘레를 이만큼 더 비운다(GPT 평가)
DETAIL_SIZE, DETAIL_SMALL = S.TEXT_CARD, S.TEXT_SMALL
ABOVE_COVER_OK = 0.0  # 대화창 위 자리가 물체를 이만큼까지 가려도 그 자리를 쓴다(더 가리면 옆 기둥과 견줌). GPT 평가로 0
DETAIL_FADE = False  # 카드가 물체를 가리면 옅게(11-26 비교안 a). 두 평가가 글자 대비 2.7:1로 떨어진다고 해 끔(자리 고르기로 피함)
_alpha = [1.0]  # 그리는 것 전체의 불투명도 배율(옅은 카드)


def fold_ops(ops: list[tuple], open_: bool) -> list[tuple]:
    """조작 목록을 한 줄씩(design_system.md 9절): 지금 조작 한 줄과 'i/N · 전체 보기 ▸'. 누르면 그 단계 동안 다 펼친다.
    지금 조작이 없으면(단계 끝) 그대로 다 보인다."""
    now = [i for i, o in enumerate(ops) if o[1] == "now"]
    if open_ or len(ops) <= FOLD_OPS_OVER or not now:
        return ops
    return [ops[now[0]], ("more_ops", S.OPS_ALL.format(i=now[0] + 1, n=len(ops)))]


def fold_hints(hints: list[tuple], open_: bool) -> list[tuple]:
    """자주 막히는 곳은 첫 하나만, 나머지는 '그 밖에 N개 ▸'(누르면 조작 목록과 함께 펼침)."""
    if open_ or len(hints) <= 1:
        return hints
    return hints[:1] + [("more_ops", S.HINTS_MORE.format(n=len(hints) - 1))]

def detail_sections(unfold: bool = False) -> list[tuple[str, list[tuple]]]:
    """[자세히]에 보일 것: (소제목, 항목들). 항목은 ("text", 글) / ("op", 상태, 글, 키) / ("hint", 글) / ("link", 설명서 주소 끝)."""
    p = _progress
    step = p.step
    goal = shown_text(step["goal"]) + (f"\n참고 치수: {step['sizes']}" if step.get("sizes") else "")
    ops = []
    for i, op in enumerate(step["ops"]):
        state = "done" if (i < p.op or p.asking or p.complete) else ("now" if i == p.op else "next")
        keys = op.get("keys")
        ops.append(("op", state, op["what"], shown_text(keys) if keys not in (None, "없음") else None))
    ops = fold_ops(ops, unfold or _ui["ops_open"] == p.index)
    sections = []
    op = p.operation
    if op is not None and not p.asking and op.get("short"):  # 대화창은 짧은 지시만 보이니 긴 안내를 여기에
        sections.append(("지금 할 일", [("text", shown_text(op["say"]))]))
    sections += [("목표 모양", [("text", goal)]), ("이 단계의 조작", ops)]
    hints = [("hint", shown_text(h)) for h in step.get("hints", [])] + [("hint", shown_text(UNDO_HINT))]
    sections.append(("자주 막히는 곳", fold_hints(hints, unfold or _ui["ops_open"] == p.index)))
    if op is not None and not p.asking and not p.complete and op.get("do"):  # 도움 3단: 힌트(위) → 보여 주기(주황 테두리) → 대신 해 주기
        sections.append(("그래도 막히면", [("action", "대신 해 주기 ›", "do_for_me"), ("text", HELP_NOTE)]))
    videos = video_links(step, op if not p.asking else None)
    if videos:
        sections.append(("영상", [("link", f"{url}|{label}") for url, label in videos]))
    if step.get("links"):
        sections.append(("설명서", [("link", link) for link in step["links"]]))
    return sections


def video_links(step: dict, op: dict | None) -> list[tuple[str, str]]:
    """영상으로 만든 과정의 영상 시각 링크: (주소, 글). 지금 조작의 시각과 단계 처음."""
    out = []
    if op is not None and op.get("video"):
        out.append((op["video"], f"이 조작: 영상 {video_course.clock(op['at'])}부터 보기"))
    if step.get("video") and not (op is not None and op.get("at") == step["video"]["at"]):
        out.append((step["video"]["url"], f"이 단계 처음: 영상 {video_course.clock(step['video']['at'])}부터 보기"))
    return out


def _detail_rows(sections, width, scale) -> list[tuple[str, float, object]]:
    """카드 안 줄들 (종류, 높이, 내용). 소제목 앞은 16, 첫 소제목 앞은 8(대화창 간격 체계)."""
    size, small = DETAIL_SIZE * scale, DETAIL_SMALL * scale
    line_h = round(size * 1.55)
    cap_row = round(26 * scale)
    fid = _fonts["body"]
    rows: list[tuple[str, float, object]] = []
    for title, items in sections:
        rows.append(("gap", (16 if rows else 8) * scale, None))
        rows.append(("title", round(small * 1.4) + 4 * scale, title))
        for item in items:
            kind = item[0]
            if kind == "text":
                rows += [("text", line_h, line) for line in wrap(item[1], width, size, fid)]
            elif kind == "hint":
                lines = wrap(item[1], width - 14 * scale, size, fid)
                rows += [("hint", line_h, (j == 0, line)) for j, line in enumerate(lines)]
            elif kind == "op":
                state, what, key = item[1:]
                kw = _width(key, small, "strong") + 12 * scale + 12 * scale if key else 0
                lines = wrap(what, width - 18 * scale - kw, size, fid)
                for j, line in enumerate(lines):
                    first = j == 0
                    rows.append(("op", cap_row if first and key else line_h, (state, line, key if first else None, first)))
            elif kind == "link":
                rows.append(("link", line_h, item[1]))
            elif kind == "more_ops":
                rows.append(("more_ops", line_h, item[1]))
            elif kind == "action":
                rows.append(("action", line_h, (item[1], item[2])))
    return rows


def _pages(rows, room):
    """줄들을 room 높이(쪽 넘김 줄 한 줄 몫을 뺀 것)에 드는 쪽들로 나눈다. 소제목·빈 줄이 쪽 끝에 홀로 남지 않게 다음 쪽으로 넘긴다."""
    pages, cur, used = [], [], 0.0
    for r in rows:
        if cur and used + r[1] > room:
            carry = []
            if r[0] in ("hint", "op") and not r[2][0 if r[0] == "hint" else 3]:  # 한 항목의 둘째 줄부터면 그 항목 첫 줄까지 함께 넘긴다
                while cur and cur[-1][0] == r[0]:
                    row = cur.pop()
                    carry.insert(0, row)
                    if row[2][0 if r[0] == "hint" else 3]:
                        break
            while cur and cur[-1][0] in ("gap", "title"):
                carry.insert(0, cur.pop())
            if not cur or sum(x[1] for x in carry) + r[1] > room:  # 넘길 것이 한 쪽보다 크면 그냥 여기서 자른다
                cur, carry = cur + carry, []
            pages.append(cur)
            while carry and carry[0][0] == "gap":  # 새 쪽 맨 위 빈 줄은 뺀다
                carry.pop(0)
            cur = carry
            used = sum(x[1] for x in cur)
        cur.append(r)
        used += r[1]
    pages.append(cur)
    return [pg for pg in pages if pg]


def _fit_rows(sections, width, room, scale):
    """room 높이에 드는 카드 줄들. 다 안 들면 쪽으로 나누고 맨 아래에 '다음 내용 ▸ 1/2' 줄(design_system.md 9절: 넘치는 것은
    모두 카드 안에서 펼침, 다른 곳으로 보내지 않음). (지금 쪽의 줄들, 카드 높이(가장 긴 쪽 기준, 넘겨도 카드가 안 뛰게), 쪽 수 정도:
    0 한 쪽 / 2 두 쪽 / 4 세 쪽 이상)"""
    header = round(DETAIL_SMALL * scale * 1.4)
    pad = 14 * scale
    line_h = round(DETAIL_SIZE * scale * S.LINE)
    rows = _detail_rows(sections, width, scale)
    body = room - 2 * pad - header
    if sum(r[1] for r in rows) <= body:
        return rows, 2 * pad + header + sum(r[1] for r in rows), 0
    nav = [("sep", 12 * scale, None), ("page", line_h, None)]
    pages = _pages(rows, max(line_h, body - sum(r[1] for r in nav)))
    n = len(pages)
    i = min(_ui["detail_page"], n - 1)
    label = S.PAGE_NEXT if i < n - 1 else S.PAGE_FIRST
    page = pages[i] + [nav[0], ("page", line_h, (label.format(i=i + 1, n=n), "page_next" if i < n - 1 else "page_first"))]
    tallest = max(sum(r[1] for r in pg) for pg in pages) + sum(r[1] for r in nav)
    return page, 2 * pad + header + tallest, 2 if n == 2 else 4

def _object_rects(context, region) -> list[tuple[float, float, float, float]]:
    """고른 물체(없으면 보이는 메시)가 화면에 차지하는 상자들(이 화면 좌표)."""
    if context.area.type != "VIEW_3D" or context.region_data is None:
        return []
    from bpy_extras.view3d_utils import location_3d_to_region_2d
    obs = list(context.selected_objects) or [o for o in context.visible_objects if o.type == "MESH"]
    rects = []
    m = OBJECT_MARGIN * context.preferences.system.ui_scale
    for ob in obs[:50]:
        pts = [location_3d_to_region_2d(region, context.region_data, ob.matrix_world @ Vector(c)) for c in ob.bound_box]
        pts = [q for q in pts if q is not None]
        if pts:
            rects.append((min(q.x for q in pts) - m, min(q.y for q in pts) - m, max(q.x for q in pts) + m, max(q.y for q in pts) + m))
    return rects


def _covered(rect, rects) -> float:
    """rect(x, y, w, h)가 물체 상자들을 가리는 넓이 비율(물체 넓이 기준, 0~1)."""
    x, y, w, h = rect
    total = sum((x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in rects)
    if total <= 0:
        return 0.0
    hit = sum(max(0, min(x + w, x1) - max(x, x0)) * max(0, min(y + h, y1) - max(y, y0)) for x0, y0, x1, y1 in rects)
    return hit / total


def _top_inset(area, region) -> float:
    """화면 위쪽에 겹쳐 그려지는 머리줄·도구 설정 줄의 높이(겹쳐 그리기일 때 그림 영역이 그 밑까지 간다)."""
    top = region.y + region.height
    lows = [r.y for r in area.regions if r.type in ("HEADER", "TOOL_HEADER") and r.height > 1 and region.y < r.y < top]
    return top - min(lows) if lows else 0.0


def detail_spots(region, left, right, bottom, box, scale, top=0.0) -> list[tuple[str, float, float, float, float]]:
    """카드를 둘 수 있는 자리들 (이름, x, 아래 y, 폭, 쓸 수 있는 높이). top: 위에 겹친 머리줄 높이."""
    dx, dy, dw, dh = box
    gap = 8 * scale
    height = region.height - top
    spots = [("above", dx, dy + dh + gap, dw, height - 12 * scale - (dy + dh + gap))]
    side_w = min(DETAIL_W * scale, (region.width - left - right) * 0.45)
    for name, x, top_margin in (("left", left + 12 * scale, 64 * scale),  # 왼쪽 위는 보기 이름 글(User Perspective)
                                ("right", region.width - right - 52 * scale - side_w, 110 * scale)):  # 오른쪽은 기즈모·내비 단추 줄
        y0 = dy + dh + gap if (x < dx + dw and x + side_w > dx) else bottom + 22 * scale
        spots.append((name, x, y0, side_w, height - top_margin - y0))
    return spots


def choose_detail(sections, spots, objects, scale, last=None):
    """자리마다 (이름, 사각형, 줄들, 다 들어갔나, 점수)를 매기고 점수가 가장 낮은 것을 고른다.
    점수: 물체를 가린 비율의 2배 + 뺀 정도(설명서 0.3, 막히는 곳까지 0.5, 잘림 1). 물체를 다 가리는 것보다 설명서를 빼는 게 낫다.
    지난번 자리는 0.05 덜 쳐서 조금 바뀔 때 튀지 않게."""
    pad_x = 16 * scale
    best = None
    for i, (name, x, y0, w, room) in enumerate(spots):
        if name == "above" and room > 60 * scale:
            rows, height, cut = _fit_rows(sections, w - 2 * pad_x - 3 * scale, room, scale)
            rect = (x, y0, w, height)
            if cut <= 2 and _covered(rect, objects) <= ABOVE_COVER_OK:
                return name, rect, rows, cut, 0.0  # UX 2차 평가 3: 대화창에 붙여 같은 폭으로 펼친다
            # 여기서 넘어가면 아래에서 다른 자리와 견준다
        if room <= 60 * scale or w <= 160 * scale:
            continue
        rows, height, cut = _fit_rows(sections, w - 2 * pad_x - 3 * scale, room, scale)
        rect = (x, y0, w, height) if name == "above" else (x, y0 + room - height, w, height)
        cover = _covered(rect, objects)
        score = (3 if cover > 0 else 0) + 2 * cover + (0, 0.3, 0.5, 0.7, 1.0)[cut] + 0.01 * i  # 하나도 안 가리는 자리가 먼저(GPT 평가)
        if name == last:
            score -= 0.05
        if best is None or score < best[4]:
            best = (name, rect, rows, cut, score)
    return best


def _draw_detail(context, region, left, right, bottom, box, scale):
    objects = _object_rects(context, region)
    pick = choose_detail(detail_sections(), detail_spots(region, left, right, bottom, box, scale, _top_inset(context.area, region)),
                         objects, scale, _ui["detail_at"])
    if pick is None:
        return
    name, (x, y, w, h), rows, _, _ = pick
    _ui["detail_at"], _ui["detail_box"] = name, (region.x + x, region.y + y, region.x + x + w, region.y + y + h)
    # 카드 자리 전체를 누를 자리로 둔다(카드 위 누르기가 뒤 물체를 고르지 않게, 마우스 올림을 알게). 안쪽 단추가 먼저 잡힌다
    _ui["buttons"].append((*_ui["detail_box"], "card"))
    hot = _ui["hover"] == "card" or _ui["hover"] == "detail" or str(_ui["hover"]).startswith("url:")
    _ui["detail_faded"] = DETAIL_FADE and not hot and _covered((x, y, w, h), objects) > 0.15  # 가장자리만 겹치면 진하게 둔다
    _alpha[0] = 0.35 if _ui["detail_faded"] else 1.0
    _draw_detail_body(region, x, y, w, h, rows, scale)
    _alpha[0] = 1.0


def _draw_detail_body(region, x, y, w, h, rows, scale):
    _hud_box(x, y, w, h, scale)
    pad_x, pad_y = 16 * scale, 14 * scale
    small = DETAIL_SMALL * scale
    tx, rx = x + pad_x + 3 * scale, x + w - pad_x
    header = round(small * 1.4)
    cy = y + h - pad_y - header
    base = _baseline(cy, header, small)
    _text(tx, base, S.CARD_TITLE, small, PATH_NOW, "strong")  # 단계 이름은 대화창에 있다(좁은 카드에서 넘치지 않게 짧게)
    close = S.CLOSE_ICON  # 닫기는 누구나 아는 아이콘 하나(NN/g Icon Usability: 닫기·검색 같은 몇 개만 글 없이 통함)
    cw = _width(close, size := DETAIL_SIZE * scale + 3 * scale)
    _text(rx - cw, _baseline(cy, header, size), close, size, TEXT if _ui["hover"] == "detail" else QUIET)
    mid_x, mid_y = rx - cw / 2, cy + header / 2  # 누를 자리 28×28
    _ui["buttons"].append((region.x + mid_x - 14 * scale, region.y + mid_y - 14 * scale,
                           region.x + mid_x + 14 * scale, region.y + mid_y + 14 * scale, "detail"))
    _draw_rows(region, tx, rx, cy, rows, scale, _ui["buttons"])


def _draw_rows(region, tx, rx, cy, rows, scale, hits):
    """카드 안 줄들(_detail_rows가 만든 것)을 cy 아래로 그린다. hits: 설명서 글 누를 자리를 적을 목록."""
    size, small = DETAIL_SIZE * scale, DETAIL_SMALL * scale
    for kind, rh, data in rows:
        cy -= rh
        if kind == "title":
            _text(tx, _baseline(cy, rh, small, "strong"), data, small, PATH_DIM, "strong")
        elif kind == "sep":  # 꼬리말 위 가는 선
            _rounded(tx, cy + rh / 2, rx - tx, 1, 0, RULE, 1)
        elif kind in ("text", "more"):
            _text(tx, _baseline(cy, rh, size), data, size, PATH_DIM if kind == "more" else TEXT)
        elif kind == "hint":
            first, line = data
            b = _baseline(cy, rh, size)
            if first:
                _text(tx, b, "·", size, QUIET)
            _text(tx + 14 * scale, b, line, size, MUTED)
        elif kind == "op":
            state, line, key, first = data
            b = _baseline(cy, rh, size)
            if first and state == "done":
                _text(tx, b, "✓", size, DONE_GREEN, "strong")
            elif first and state == "now":
                t = round(size * 0.5)
                _triangle(tx + 1 * scale, cy + (rh - t) / 2, t, "right", BRAND)
            elif first:
                _text(tx + 2 * scale, b, "·", size, QUIET)
            color = TEXT if state == "now" else (PATH_DIM if state == "done" else NEXT_OP)
            if state == "now":
                _alpha[0] = _enter()
            _text(tx + 18 * scale, b, line, size, color, "strong" if state == "now" else "body")
            if key:
                kw = _width(key, small, "strong")
                _keycap(rx - kw - 12 * scale, cy + (rh - round(20 * scale)) / 2, kw, round(20 * scale), key, small, scale,
                        BRAND if state == "now" else CAP_LINE_OFF)
            _alpha[0] = 1.0
        elif kind == "page":  # 쪽 넘김(누르면 다음 쪽, 마지막 쪽이면 처음으로)
            text, action = data
            b = _baseline(cy, rh, size)
            hot = _ui["hover"] == action
            lw = _width(text, size)
            _text(rx - lw, b, text, size, TEXT if hot else PATH_NOW)
            hits.append((region.x + rx - lw - 8 * scale, region.y + cy, region.x + rx + 8 * scale, region.y + cy + rh, action))
        elif kind == "more_ops":  # 접힌 조작 요약(누르면 펼침)
            b = _baseline(cy, rh, size)
            hot = _ui["hover"] == "ops_open"
            if data.startswith("✓ "):
                _text(tx, b, "✓", size, DONE_GREEN, "strong")
                data = data[2:]
            lw = _width(data, size)
            _text(tx + 18 * scale, b, data, size, TEXT if hot else PATH_DIM)
            hits.append((region.x + tx, region.y + cy, region.x + tx + 18 * scale + lw, region.y + cy + rh, "ops_open"))
        elif kind == "action":  # 누르면 그 일을 하는 글(링크처럼 밑줄)
            label, action = data
            lw = _width(label, size, "strong")
            b = _baseline(cy, rh, size)
            hot = _ui["hover"] == action
            _text(tx, b, label, size, TEXT if hot else BRAND, "strong")
            _rounded(tx, b - 3 * scale, lw, 1 * scale, 0, BRAND, 1)
            hits.append((region.x + tx, region.y + cy, region.x + tx + lw, region.y + cy + rh, action))
        elif kind == "link":
            if data.startswith("https://"):  # 영상 링크: "주소|글"
                url, _, label = data.partition("|")
                action = "url:" + url
            else:
                label = data.split("/")[-1].replace(".html", "").replace("#", " › ")
                action = "url:" + MANUAL + data
            lw = _width(label, size)
            b = _baseline(cy, rh, size)
            hot = _ui["hover"] == action
            _text(tx, b, label, size, TEXT if hot else PATH_NOW)
            _rounded(tx, b - 3 * scale, lw, 1 * scale, 0, BRAND if hot else LINK_LINE, 1)
            hits.append((region.x + tx, region.y + cy, region.x + tx + lw, region.y + cy + rh, action))


def _keycap(x, y, kw, cap_h, key, size, scale, line):
    """키캡 하나(아래 2px 줄 색 line). 대화창 본문과 자세히 카드가 같이 쓴다."""
    gap = 6 * scale
    _rounded(x + 1, y, kw + 2 * gap, cap_h, 4 * scale, line)
    _rounded(x + 1, y + 2 * scale, kw + 2 * gap, cap_h - 2 * scale, 4 * scale, CAP_EDGE)
    _rounded(x + 2, y + 2 * scale + 1, kw + 2 * gap - 2, cap_h - 2 * scale - 2, 4 * scale - 1, CAP_FACE)
    _text(x + 1 + gap, _baseline(y + 2 * scale, cap_h - 2 * scale, size, "strong"), key, size, CAP_TEXT, "strong")


def _key_token() -> str | None:
    """지금 조작의 키(본문에서 키캡으로 보일 것). 마우스 조작처럼 한글이 든 것은 키캡으로 그리지 않는다."""
    op = _progress.operation if _progress and not _progress.asking else None
    keys = op and op.get("keys")
    if not keys or keys == "없음" or re.search("[가-힣]", keys):
        return None
    return shown_text(keys)


def _draw_line(x, y, line, key, size, scale, pal):
    """본문 한 줄. 줄에 지금 키가 있으면 처음 한 번을 키캡으로 그린다."""
    at = line.find(key) if key else -1
    if at < 0:
        _text(x, y, line, size, TEXT)
        return
    x += _text(x, y, line[:at], size, TEXT)
    kw = _width(key, size, "strong")
    cap_h, gap = round(21 * scale), 6 * scale
    _keycap(x, y - (cap_h - size * 0.72) / 2, kw, cap_h, key, size, scale, pal["cap_line"])
    x += kw + 2 * gap + 4 * scale
    _text(x, y, line[at + len(key):], size, TEXT)


ARROW = {"back": "left", "next": "right"}
PRIMARY = {"next", "yes"}
RIGHT = PRIMARY | {"no"}  # 오른쪽에 모는 단추. 왼쪽 [◀ 뒤로][자세히]는 어느 때나 같은 자리(11-26 사용자: 단추가 왔다갔다)
TEXT_ONLY = {"detail"}


def _baseline(y, h, size, kind="body"):
    """칸(y, h) 안에서 한글이 세로 가운데 오는 글자 기준선."""
    fid = _fonts[kind]
    blf.size(fid, size)
    return y + (h - blf.dimensions(fid, "가")[1]) / 2 + size * 0.04


def _triangle(x, y, s, direction, color):
    """글자 대신 그리는 작은 화살표(글꼴마다 ◀▶ 모양·굵기가 달라서)."""
    pts = [(x, y), (x, y + s), (x + s * 0.8, y + s / 2)] if direction == "right" else \
          [(x + s * 0.8, y), (x + s * 0.8, y + s), (x, y + s / 2)]
    shader = gpu.shader.from_builtin("UNIFORM_COLOR")
    shader.uniform_float("color", color)
    gpu.state.blend_set("ALPHA")
    batch_for_shader(shader, "TRIS", {"pos": pts}).draw(shader)


def _draw_buttons(region, buttons, x, y, right, h, size, scale, pal, hits=None):
    """단추 줄: 보조(뒤로·아직)는 왼쪽 회색 채움, 자세히는 글자만, 할 일 하나(다음·네)는 오른쪽 끝.
    할 일 하나만 주황 채움(11-26 사용자)."""
    arrow = round(size * 0.45)
    side = 14 * scale

    def one(bx, label, action, kind_of):
        text = label.replace("◀", "").replace("▶", "").strip()
        d = ARROW.get(action)
        strong = kind_of == "primary"
        kind = "strong" if strong else "body"
        tw = _width(text, size, kind)
        w = round(tw + 2 * side + (arrow + 7 * scale if d else 0))
        if kind_of == "primary":  # 다음·네: 주황 채움
            bx -= w
            edge = fill = pal["accent"]
            color = pal["on_accent"]
        elif kind_of == "text":
            edge = fill = None
            color = TEXT if (action == "detail" and (_ui["detail"] or _ui["hover"] == "detail")) else PATH_NOW
        else:
            edge, fill, color = SECONDARY_EDGE, SECONDARY, TEXT
        if edge:
            _rounded(bx, y, w, h, 4 * scale, edge)
            _rounded(bx + 1, y + 1, w - 2, h - 2, 4 * scale - 1, BASE_SOLID)
            _rounded(bx + 1, y + 1, w - 2, h - 2, 4 * scale - 1, fill)
        cx = bx + side
        ay = y + (h - arrow) / 2
        if d == "left":
            _triangle(cx, ay, arrow, "left", color)
            cx += arrow + 7 * scale
        _text(cx, _baseline(y, h, size, kind), text, size, color, kind)
        if d == "right":
            _triangle(cx + tw + 7 * scale, ay, arrow, "right", color)
        (_ui["buttons"] if hits is None else hits).append((region.x + bx, region.y + y, region.x + bx + w, region.y + y + h, action))
        return bx, w

    bx = right
    for label, action in reversed([b for b in buttons if b[1] in RIGHT]):  # 오른쪽 끝부터: 주 단추, 그 왼쪽에 계속 고치기
        if action in PRIMARY:
            bx, _ = one(bx, label, action, "primary")
        else:
            w = _button_width(label, action, size, scale)
            one(bx - w, label, action, "secondary")
            bx -= w
        bx -= 8 * scale
    lx = x
    for label, action in [b for b in buttons if b[1] not in RIGHT]:
        kind_of = "text" if action in TEXT_ONLY else "secondary"
        if kind_of == "text":
            lx -= 6 * scale  # 글자만인 단추는 글자를 앞 단추 간격에 맞춘다
        _, w = one(lx, label, action, kind_of)
        lx += w + 8 * scale


def _draw_bar(groups, x, y, width, h, scale, pal):
    """구간마다 묶은 단계 칸(모두 같은 높이·반경 2). 마친 칸·지금 칸(마친 조작만큼)·남은 칸, 구간 사이는 8 띄움."""
    cell_gap, group_gap = 3 * scale, 8 * scale
    cells = sum(len(g) for g in groups)
    cell_w = (width - cell_gap * (cells - len(groups)) - group_gap * (len(groups) - 1)) / cells
    r = 2 * scale
    cx = x
    for group in groups:
        for state, _fill in group:
            _rounded(cx, y, cell_w, h, r, TRACK, 2)
            if state == "done":
                _rounded(cx, y, cell_w, h, r, pal["done"], 2)
            elif state == "now":
                _rounded(cx, y, cell_w, h, r, pal["now"], 2)
            cx += cell_w + cell_gap
        cx += group_gap - cell_gap


def press(action: str) -> None:
    """대화창 단추 하나를 누른 일."""
    if action == "fold":
        _ui["folded"], _ui["unseen"], _ui["opened"] = True, False, False
    elif action == "unfold":
        _ui["folded"], _ui["unseen"], _ui["opened"] = False, False, True
    elif action == "detail" and _ui["narrow"] and not _ui["detail"]:
        open_sidebar(bpy.context)  # 사이드바 자리에 같은 모양 카드(대화창+자세히)를 그리니 좁은 3D 화면은 비운다
        _ui["side"], _ui["folded"], _ui["unseen"], _ui["opened"] = True, True, False, False
    elif action == "side_close":
        close_side(bpy.context)
    elif action == "detail":
        _ui["detail"], _ui["detail_at"], _ui["detail_page"] = not _ui["detail"], None, 0
    elif action == "page_next":
        _ui["detail_page"] += 1
    elif action == "page_first":
        _ui["detail_page"] = 0
    elif action == "ops_open":
        _ui["ops_open"] = _progress.index if _progress else None  # 이 단계에서만 펼침
    elif action == "card":  # 카드 빈 곳: 아무 일 없이 누르기만 받는다
        pass
    elif action.startswith("url:"):
        bpy.ops.wm.url_open(url=action[4:])
    elif action == "do_for_me":
        problem = do_for_me(bpy.context)
        if problem:
            print(f"[도우미] {problem}")
    elif _progress is not None:
        _ui["detail_page"] = 0  # 단계·조작이 바뀌면 자세히는 첫 쪽부터
        if action == "yes" and _progress.asking:
            _ui["flash"] = (_progress.step["name"], time.monotonic() + FLASH_SECONDS)
        {"next": _progress.next, "back": _progress.back, "yes": lambda: _progress.answer(True),
         "no": lambda: _progress.answer(False)}[action]()


def open_sidebar(context) -> None:
    """대화창을 띄운 3D 화면의 사이드바(N)를 열고 '도우미' 탭으로. 탭 바꾸기는 Region.active_panel_category인데,
    사이드바가 한 번 그려져 탭 목록이 생긴 뒤에야 쓸 수 있다(5.2.5 실행으로 확인: 열자마자 쓰면 읽기 전용 오류). 그래서 그려질 때까지 몇 번 다시 본다."""
    area = host_area(context.screen)
    area.spaces.active.show_region_ui = True
    area.tag_redraw()
    tries = [10]

    def set_tab():
        ui = next((r for r in area.regions if r.type == "UI"), None)
        if ui is not None and not ui.is_property_readonly("active_panel_category"):
            ui.active_panel_category = S.TAB
            area.tag_redraw()
            return None
        tries[0] -= 1
        return 0.1 if tries[0] > 0 else None

    bpy.app.timers.register(set_tab, first_interval=0.1)


def close_side(context) -> None:
    """사이드바 카드를 닫고 3D 화면의 대화창을 다시 편다."""
    area = host_area(context.screen)
    if area is not None and area.type == "VIEW_3D":
        area.spaces.active.show_region_ui = False
        area.tag_redraw()
    _ui["side"], _ui["side_buttons"] = False, []
    _ui["folded"], _ui["opened"] = False, True


def _side_region(context):
    """사이드바 카드를 그릴 UI 영역(대화창을 띄운 3D 화면의 사이드바가 열려 있고 '도우미' 탭일 때)."""
    area = host_area(context.screen)
    if area is None or area.type != "VIEW_3D" or not area.spaces.active.show_region_ui:
        return None
    ui = next((r for r in area.regions if r.type == "UI" and r.width > 1), None)
    return ui if ui is not None and ui.active_panel_category == S.TAB else None


SIDE_TABS = 22
STRIP_TEXT_MIN = 120  # 한 줄 띠에서 지시에 남길 최소 폭(15px 글 8자쯤). 모자라면 지시 줄을 따로 둔다
SIDE_MIN_LINES = 5  # 사이드바 카드에 자세히 줄을 넣을 최소 높이(쪽 넘김 줄 포함 줄 수). 그보다 낮으면 지시만  # 사이드바 오른쪽 탭 줄 폭(배율 1, 실행 화면에서 잰 어림). 카드가 탭을 덮지 않게


def draw_side():
    """좁은 3D 화면의 [자세히]: 사이드바 자리에 대화창과 같은 HUD 카드를 직접 그린다(11-26 사용자: 사이드바만 다른 디자인).
    위에서 아래로 경로 줄(단계 이름·i/N) / 지시 / 자세히 줄들 / 단추 / 진행 막대. Blender 패널 글은 카드가 덮는다."""
    context = bpy.context
    if _progress is None or OUTSIDE["on"] or not _ui["side"] or context.region != _side_region(context):
        return
    region = context.region
    scale = context.preferences.system.ui_scale
    hits = _ui["side_buttons"] = []
    gpu.state.blend_set("ALPHA")
    pad_x, pad_y = 14 * scale, 12 * scale
    small, size = 12 * scale, 15 * scale
    x, y = 6 * scale, 6 * scale
    w, h = region.width - 12 * scale - SIDE_TABS * scale, region.height - 12 * scale
    _rounded(0, 0, w + 12 * scale, region.height, 0, BASE_SOLID, 1)  # 밑의 Blender 패널이 카드 가장자리로 비치지 않게
    _hud_box(x, y, w, h, scale)
    hits.append((region.x + x, region.y + y, region.x + x + w, region.y + y + h, "card"))
    tx, rx = x + pad_x + 3 * scale, x + w - pad_x
    view = dialog_view()
    # 경로 줄: 단계 이름(줄 바꿈) · i/N · 닫기 ×(자세히 카드와 같은 자리, 단추 줄이 한 줄에 들게)
    path_row = round(small * 1.4)
    count = view["count"]
    name = S.CONFIRM.format(name=view["name"]) if _progress.asking else view["name"]
    close_size = DETAIL_SIZE * scale + 3 * scale
    cw = _width(S.CLOSE_ICON, close_size)
    count_x = rx - cw - 12 * scale - _width(count, small)
    cy = y + h - pad_y
    for i, line in enumerate(wrap(name, count_x - 12 * scale - tx, small, _fonts["strong"])):
        cy -= path_row
        if i == 0:
            _text(count_x, _baseline(cy, path_row, small), count, small, PATH_DIM)
            _text(rx - cw, _baseline(cy, path_row, close_size), S.CLOSE_ICON, close_size,
                  TEXT if _ui["hover"] == "side_close" else QUIET)
            mid_x, mid_y = rx - cw / 2, cy + path_row / 2  # 누를 자리 28×28
            hits.append((region.x + mid_x - 14 * scale, region.y + mid_y - 14 * scale,
                         region.x + mid_x + 14 * scale, region.y + mid_y + 14 * scale, "side_close"))
        _text(tx, _baseline(cy, path_row, small), line, small, PATH_NOW, "strong")
    # 아래: 단추 줄(넓으면 한 줄, 좁으면 오른쪽 무리를 위에) + 진행 막대
    buttons = [b for b in view["buttons"] if b[1] != "detail"]  # 닫기는 위의 ×
    bsize, button_h = small + 1 * scale, round(28 * scale)
    left = [b for b in buttons if b[1] not in RIGHT]
    right = [b for b in buttons if b[1] in RIGHT]
    span = sum(_button_width(lb, a, bsize, scale) + 8 * scale for lb, a in buttons)
    by = y + pad_y + 4 * scale + 12 * scale
    if span <= rx - tx:
        _draw_buttons(region, buttons, tx, by, rx, button_h, bsize, scale, PAL, hits)
        top = by + button_h
    else:
        _draw_buttons(region, left, tx, by, rx, button_h, bsize, scale, PAL, hits)
        _draw_buttons(region, right, tx, by + button_h + 8 * scale, rx, button_h, bsize, scale, PAL, hits)
        top = by + 2 * button_h + 8 * scale
    _draw_bar(view["bar"], tx, y + pad_y, rx - tx, 4 * scale, scale, PAL)
    # 지시
    key = _key_token()
    line_h = round(size * 1.55)
    cy -= 8 * scale
    op = _progress.operation
    say = [shown_text(op["say"])] if op is not None and not _progress.asking else view["lines"]  # 사이드바 카드는 긴 안내를 먼저
    text_w = rx - tx - (12 * scale if key else 0)
    lines = wrap("\n".join(say), text_w, size, _fonts["body"])
    if len(lines) * line_h > (cy - top) * 0.5:  # 남은 높이의 절반을 넘으면 짧은 지시로
        lines = wrap("\n".join(view["lines"]), text_w, size, _fonts["body"])
    most = max(1, int((cy - top - 8 * scale) // line_h))  # 단추 줄을 덮지 않게(11-26 Mac 확인: 낮은 Scripting에서 넷째 줄이 [뒤로]에 가림)
    if len(lines) > most:  # 남는 뒤는 대화창으로 돌아가 보거나 사이드바를 넓히면 보인다
        lines = lines[:most - 1] + [_cut(lines[most - 1], " …", text_w, size)]
    for line in lines:
        cy -= line_h
        _draw_line(tx, _baseline(cy, line_h, size), line, key if key and key in line else None, size, scale, PAL)
    # 가운데: 자세히 줄들(남은 높이만큼, 넘치면 _fit_rows가 줄임)
    room = cy - 12 * scale - (top + 12 * scale)
    sections = [sec for sec in detail_sections() if sec[0] != "지금 할 일"]  # 지시 자리에 이미 있다
    if room < SIDE_MIN_LINES * round(DETAIL_SIZE * scale * S.LINE):
        # 몇 줄 안 되는 자리를 쪽으로 나누면 한 쪽에 한두 줄뿐이라, 통째로 드는 소제목 묶음만 순서대로 넣는다
        rows = []
        for sec in sections:
            part = _detail_rows([sec], rx - tx, scale)
            if rows:
                part[0] = ("gap", 16 * scale, None)
            if sum(r[1] for r in rows + part) <= room:
                rows += part
    else:
        rows, _, _ = _fit_rows(sections, rx - tx, room + 2 * 14 * scale + round(DETAIL_SMALL * scale * 1.4), scale)
    if rows:
        _rounded(tx, cy - 6 * scale, rx - tx, 1, 0, RULE, 1)
        _draw_rows(region, tx, rx, cy - 6 * scale, rows, scale, hits)
    gpu.state.blend_set("NONE")


def button_at(x: float, y: float) -> str | None:
    for x0, y0, x1, y1, action in reversed(_ui["side_buttons"]):
        if x0 <= x <= x1 and y0 <= y <= y1:
            return action
    for x0, y0, x1, y1, action in reversed(_ui["buttons"]):
        if x0 <= x <= x1 and y0 <= y <= y1:
            return action
    return None


class TUTOR_OT_practice_clicks(bpy.types.Operator):
    """대화창 단추 누르기를 받는다(따라 하기 중에만 돈다)"""
    bl_idname = "tutor.practice_clicks"
    bl_label = "따라 하기 대화창"

    def invoke(self, context, event):
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if _progress is None:
            return {"FINISHED"}
        if event.type in ("MOUSEMOVE", "LEFTMOUSE", "RIGHTMOUSE", "ESC", "RET", "NUMPAD_ENTER"):
            if spotlight.note_viewport_event():
                redraw(context)
        if OUTSIDE["on"]:
            return {"PASS_THROUGH"}
        if event.type == "MOUSEMOVE":  # 올린 단추가 바뀌면(접기 설명 띄우기) 다시 그린다
            hover = button_at(event.mouse_x, event.mouse_y)
            if hover != _ui["hover"]:
                _ui["hover"] = hover
                redraw(context)
            return {"PASS_THROUGH"}
        if event.type == "LEFTMOUSE" and event.value == "PRESS":
            action = button_at(event.mouse_x, event.mouse_y)
            if action:
                if _progress is not None and action in ("next", "back", "yes", "no"):
                    _progress.on_state(snapshot(context))  # 누른 순간의 상태를 기준으로
                press(action)
                if _progress is not None and _progress.revisiting:
                    _progress.on_state(snapshot(context))
                save(context)
                redraw(context)
                return {"RUNNING_MODAL"}
        return {"PASS_THROUGH"}


def _clicks_running(wm) -> bool:
    return any(op.bl_idname == "TUTOR_OT_practice_clicks" for w in wm.windows for op in w.modal_operators)


def _ensure_clicks(context) -> None:
    """따라 하기 중인데 누르기·메뉴 닫힘 감시 조작이 없으면(시작·파일 열기 뒤) 첫 창에서 켠다."""
    wm = context.window_manager
    if _progress is None or not wm.windows or _clicks_running(wm):
        return
    with context.temp_override(window=wm.windows[0]):
        bpy.ops.tutor.practice_clicks("INVOKE_DEFAULT")


# --- 머리줄·사이드바 ---------------------------------------------------------------------------

_COURSE_ITEMS: list[tuple[str, str, str]] = []


def _course_items(self, context):
    """과정 고르기 목록. Blender는 이 글들을 붙잡아 두지 않아, 모듈에 두지 않으면 메뉴 글자가 깨진다
    (bpy.props.EnumProperty 문서의 items 함수 경고, Mac에서 '0$ P'처럼 보였음)."""
    if not _COURSE_ITEMS:
        _COURSE_ITEMS.extend((cid, c["name"], c.get("summary", "")) for cid, c in courses().items())
    return _COURSE_ITEMS


class TUTOR_OT_practice_start(bpy.types.Operator):
    """연습 과정을 처음부터 시작한다"""
    bl_idname = "tutor.practice_start"
    bl_label = "연습 과정 시작"
    course: bpy.props.EnumProperty(name="과정", items=_course_items)
    step: bpy.props.StringProperty(default="")

    def execute(self, context):
        start(self.course, context, self.step)
        return {"FINISHED"}


_video_pick: dict = {}  # 커리큘럼 목록에서 마지막으로 연 영상(과정 만들기 창에 미리 채움)


class TUTOR_OT_video_open(bpy.types.Operator):
    """커리큘럼 영상을 브라우저로 연다(다음에 '복사한 자막으로 과정 만들기'에 주소가 미리 채워진다)"""
    bl_idname = "tutor.video_open"
    bl_label = "커리큘럼 영상 열기"
    n: bpy.props.IntProperty()

    def execute(self, context):
        video = next(v for v in catalog()["videos"] if v["n"] == self.n)
        _video_pick.clear()
        _video_pick.update(video)
        bpy.ops.wm.url_open(url=video["url"])
        return {"FINISHED"}


class TUTOR_MT_video_catalog(bpy.types.Menu):
    bl_label = "커리큘럼 영상"
    bl_idname = "TUTOR_MT_video_catalog"

    def draw(self, context):
        data = catalog()
        for stage in data["stages"]:
            videos = [v for v in data["videos"] if v["stage"] == stage and not v["playlist"]]
            if not videos:
                continue
            self.layout.label(text=stage)
            for v in videos:
                head = f"[{v['field']}] " if v.get("field") else ""
                self.layout.operator("tutor.video_open", text=f"   {head}{v['title'][:48]} ({v['length'].split(' ')[0]})").n = v["n"]


class TUTOR_OT_practice_from_video(bpy.types.Operator):
    """영상의 '스크립트 표시' 글을 복사해 두고 누르면, 그 자막으로 따라 하기 과정을 만들어 시작한다(돈 들지 않음)"""
    bl_idname = "tutor.practice_from_video"
    bl_label = "복사한 자막으로 과정 만들기"
    url: bpy.props.StringProperty(name="영상 주소")
    title: bpy.props.StringProperty(name="영상 제목(버전 판정에 씀)")
    transcript: bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"})  # 비우면 클립보드(시험·스크립트용)

    def invoke(self, context, event):
        if _video_pick:
            self.url, self.title = _video_pick["url"], _video_pick["title"]
        return context.window_manager.invoke_props_dialog(self, width=520)

    def execute(self, context):
        pick = _video_pick if _video_pick.get("url") == self.url else {}
        stated = pick.get("version", "") if "명시" in pick.get("version", "") else ""
        try:
            made = video_course.build_course(self.url, self.transcript or context.window_manager.clipboard, self.title,
                                             description=stated, stage=pick.get("stage", ""))
        except ValueError as err:
            self.report({"ERROR"}, str(err))
            return {"CANCELLED"}
        save_user_course(made)
        start(made["id"], context)
        self.report({"INFO"}, made["summary"])
        return {"FINISHED"}


class TUTOR_OT_practice_stop(bpy.types.Operator):
    """따라 하기를 그만둔다(이 파일에 적힌 진행도 지운다)"""
    bl_idname = "tutor.practice_stop"
    bl_label = "따라 하기 그만두기"

    def execute(self, context):
        stop(context)
        redraw(context)
        return {"FINISHED"}


HELP_NOTE = "대신 해 준 단계는 '도움 받음'으로 적혀서, 그 단원은 저절로 끝나지 않아요."


def _main_view(context):
    """가장 큰 3D 화면의 (창, 칸, 그리는 곳). 대신 해 주는 조작은 사람이 거기서 한 것처럼 돌린다."""
    found = [(w, a) for w in context.window_manager.windows for a in w.screen.areas if a.type == "VIEW_3D"]
    if not found:
        return None
    window, area = max(found, key=lambda wa: wa[1].width * wa[1].height)
    return window, area, next(r for r in area.regions if r.type == "WINDOW")


def do_for_me(context) -> str | None:
    """도움 3단의 셋째 '대신 해 주기': 지금 조작의 '대신' 동작을 돌린다. 못 하면 까닭(글), 하면 None."""
    p = _progress
    op = p.operation if p is not None and not p.asking and not p.complete else None
    if op is None or not op.get("do"):
        return "이 조작은 대신 해 줄 수 없어요."
    view = _main_view(context)
    if view is None:
        return "3D 화면이 없어요."
    window, area, region = view
    for action in op["do"]:  # 고를 물체가 없으면 아무것도 하기 전에 멈춘다(반쯤 하고 멈추지 않게)
        if "select_type" in action and not any(o.type == action["select_type"] for o in context.scene.objects):
            return f"장면에 {action['select_type']} 물체가 없어요."
    p.on_state(snapshot(context))  # 누른 순간의 상태를 기준으로(감지는 이 뒤에 바뀐 것을 본다)
    try:
        with context.temp_override(window=window, area=area, region=region):
            for action in op["do"]:
                if "op" in action:
                    mod, name = action["op"].split(".")
                    getattr(getattr(bpy.ops, mod), name)("INVOKE_DEFAULT" if action.get("invoke") else "EXEC_DEFAULT",
                                                         **action.get("props", {}))
                    add_op(action["op"])  # 스크립트로 부른 조작은 조작 기록에 안 남아 '방금 조작'에 직접 넣는다
                elif "select_type" in action:
                    ob = next(o for o in context.scene.objects if o.type == action["select_type"])
                    for other in context.view_layer.objects:
                        other.select_set(False)
                    ob.select_set(True)
                    context.view_layer.objects.active = ob
                else:
                    *path, last = action["prop"].split(".")
                    owner = context.view_layer.objects.active
                    for part in path:
                        owner = getattr(owner, part)
                    setattr(owner, last, getattr(owner, last) * action["times"])
        bpy.ops.ed.undo_push(message="도우미가 대신 함")
    except (RuntimeError, AttributeError, TypeError) as err:
        return f"대신 하지 못했어요: {err}"
    p.mark_helped()
    save(context)
    redraw(context)
    return None


class TUTOR_OT_practice_do_for_me(bpy.types.Operator):
    """막혔을 때 지금 조작을 도우미가 대신 해요. 대신 한 단계는 '도움 받음'으로 적혀요"""
    bl_idname = "tutor.practice_do_for_me"
    bl_label = "대신 해 주기"

    @classmethod
    def poll(cls, context):
        p = _progress
        op = p.operation if p is not None and not p.asking and not p.complete else None
        return bool(op and op.get("do"))

    def execute(self, context):
        problem = do_for_me(context)
        if problem:
            self.report({"WARNING"}, problem)
            return {"CANCELLED"}
        self.report({"INFO"}, "도우미가 대신 했어요. " + HELP_NOTE)
        return {"FINISHED"}


class TUTOR_OT_practice_move(bpy.types.Operator):
    """다음·뒤로·단계 고르기·단계 끝 물음에 답하기"""
    bl_idname = "tutor.practice_move"
    bl_label = "따라 하기"
    action: bpy.props.EnumProperty(items=[(a, a, "") for a in ("next", "back", "yes", "no", "goto")])
    index: bpy.props.IntProperty(default=0)

    @classmethod
    def description(cls, context, props):
        return {"next": "이 조작을 한 것으로 치고 다음으로 넘어가요", "back": "앞 조작으로 돌아가요",
                "yes": "다음 단계로 가요", "no": "이 단계에 더 머물러요", "goto": "이 단계로 바로 가요"}[props.action]

    def execute(self, context):
        if _progress is None:
            return {"CANCELLED"}
        _progress.on_state(snapshot(context))  # 누른 순간의 상태를 기준으로
        {"next": _progress.next, "back": _progress.back, "yes": lambda: _progress.answer(True),
         "no": lambda: _progress.answer(False), "goto": lambda: _progress.go_to(self.index)}[self.action]()
        if _progress.revisiting:
            _progress.on_state(snapshot(context))
        save(context)
        redraw(context)
        return {"FINISHED"}


class TUTOR_MT_practice_steps(bpy.types.Menu):
    bl_label = "단계 고르기"
    bl_idname = "TUTOR_MT_practice_steps"

    def draw(self, context):
        if _progress is None:
            return
        section = None
        for i, step in enumerate(_progress.steps):
            if step["section"] != section:
                section = step["section"]
                self.layout.label(text=section)
            mark = "✓ " if step["label"] in _progress.finished else ""
            op = self.layout.operator("tutor.practice_move", text=f"   {mark}{i + 1}. {step['name']}")
            op.action, op.index = "goto", i


def draw_header(self, context):
    if OUTSIDE["on"]:  # 바깥 앱이 그린다
        return
    layout = self.layout
    if _progress is None:
        layout.operator_menu_enum("tutor.practice_start", "course", text="따라 하기", icon="PLAY")
        return
    p = _progress
    row = layout.row(align=True)
    if not (_ui["folded"] or _ui["auto_folded"]):  # 대화창이 보이면 머리줄엔 단계 고르기·도움말만(같은 단추가 두 곳에 뜨지 않게)
        row.menu("TUTOR_MT_practice_steps", text=f"{p.index + 1}/{len(p.steps)}단계")
        row.popover("TUTOR_PT_practice", text="", icon="QUESTION")
        return
    if p.asking:
        row.alert = True
        row.operator("tutor.practice_move", text=S.YES).action = "yes"
        row.alert = False
        row.operator("tutor.practice_move", text=STAY).action = "no"
        return
    row.operator("tutor.practice_move", text="", icon="TRIA_LEFT").action = "back"
    row.menu("TUTOR_MT_practice_steps", text=f"{p.index + 1}/{len(p.steps)}단계")
    if not p.complete:
        row.operator("tutor.practice_move", text="다음", icon="TRIA_RIGHT").action = "next"
    row.popover("TUTOR_PT_practice", text="", icon="QUESTION")


def _labels(layout, text: str, width: float, size: float) -> None:
    col = layout.column(align=True)
    col.scale_y = 0.8
    for line in wrap(text, width, size):  # 사이드바는 Blender 글꼴(0번)
        col.label(text=line)


class TUTOR_PT_practice(bpy.types.Panel):
    bl_label = "따라 하기"
    bl_idname = "TUTOR_PT_practice"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = S.TAB
    bl_ui_units_x = 18

    @classmethod
    def poll(cls, context):
        return not OUTSIDE["on"]

    def draw(self, context):
        layout = self.layout
        scale = context.preferences.system.ui_scale
        # 패널 안쪽 여백·상자 테두리만큼 빼고, 화면 글꼴 크기로 잰다(Mac에서 '…'로 잘려 넉넉히 잡음)
        width = max((context.region.width if context.region.type == "UI" else 18 * 20 * scale) - 44 * scale, 120)
        size = context.preferences.ui_styles[0].widget.points * scale * 1.08
        if _progress is None:
            layout.label(text="연습 과정을 골라 시작해요.")
            stage = None
            for cid, c in sorted(courses().items(), key=lambda kv: (kv[1].get("stage") or "", kv[1].get("level") == "영상")):
                if (c.get("stage") or "") != stage:
                    stage = c.get("stage") or ""
                    if stage:
                        layout.label(text=stage, icon="BOOKMARKS")
                layout.operator("tutor.practice_start", text=c["name"], icon="PLAY").course = cid
                _labels(layout, c.get("summary", ""), width, size)
            box = layout.box()
            box.label(text="영상으로 과정 만들기", icon="FILE_MOVIE")
            _labels(box, VIDEO_HOWTO, width - 20 * scale, size)
            box.menu("TUTOR_MT_video_catalog", text="커리큘럼 영상 고르기")
            box.operator("tutor.practice_from_video", icon="PASTEDOWN")
            return
        p = _progress
        step = p.step
        layout.label(text=f"{p.course['name']} · {p.index + 1}/{len(p.steps)}단계", icon="BOOKMARKS")
        layout.label(text=step["name"])
        head, body, foot = card_lines()
        box = layout.box()
        _labels(box, "\n".join(body), width - 20 * scale, size)
        _labels(box, foot, width - 20 * scale, size)
        if p.asking:
            row = box.row(align=True)
            row.operator("tutor.practice_move", text=S.YES).action = "yes"
            row.operator("tutor.practice_move", text=STAY).action = "no"
        row = layout.row(align=True)
        row.operator("tutor.practice_move", text="뒤로", icon="TRIA_LEFT").action = "back"
        row.menu("TUTOR_MT_practice_steps", text="단계")
        if not p.complete:
            row.operator("tutor.practice_move", text="다음", icon="TRIA_RIGHT").action = "next"

        col = layout.column(align=True)
        col.label(text="목표 모양")
        _labels(col, shown_text(step["goal"]), width, size)
        if step.get("sizes"):
            _labels(col, "참고 치수: " + step["sizes"], width, size)
        col = layout.column(align=True)
        col.label(text="이 단계의 조작")
        for i, op in enumerate(step["ops"]):
            mark = "✓" if i < p.op else ("▶" if i == p.op else "·")
            _labels(col, f"{mark} {op['what']}  [{shown_text(op['keys'])}]" if op.get("keys") not in (None, "없음") else f"{mark} {op['what']}",
                    width, size)
        if step.get("hints"):
            col = layout.column(align=True)
            col.label(text="자주 막히는 곳", icon="INFO")
            for hint in step["hints"]:
                _labels(col, "· " + shown_text(hint), width, size)
        if p.operation is not None and not p.asking and not p.complete and p.operation.get("do"):
            col = layout.column(align=True)
            col.label(text="그래도 막히면")
            col.operator("tutor.practice_do_for_me", icon="HAND")
            _labels(col, HELP_NOTE, width, size)
        videos = video_links(step, p.operation if not p.asking else None)
        if videos:
            col = layout.column(align=True)
            col.label(text="영상")
            for url, label in videos:
                col.operator("wm.url_open", text=label, icon="PLAY").url = url
        if step.get("links"):
            col = layout.column(align=True)
            col.label(text="설명서")
            for link in step["links"]:
                col.operator("wm.url_open", text=link.split("/")[-1].replace(".html", " "), icon="URL").url = MANUAL + link
        layout.operator("tutor.practice_stop", text="그만두기", icon="CANCEL")


VIDEO_HOWTO = ("1. 커리큘럼 영상을 고르거나 YouTube 영상을 직접 열어요.\n"
               "2. 영상 설명의 '...더보기' > '스크립트 표시'를 열고 글을 모두 골라 복사해요.\n"
               "3. 아래 버튼을 누르고 주소를 확인해요.\n"
               "자막에서 아는 조작은 도우미가 확인하고, 나머지는 영상을 보고 [다음]을 눌러요.")

CLASSES = (TUTOR_OT_practice_clicks, TUTOR_OT_practice_start, TUTOR_OT_practice_stop, TUTOR_OT_practice_move,
           TUTOR_OT_practice_do_for_me, TUTOR_MT_practice_steps,
           TUTOR_OT_video_open, TUTOR_MT_video_catalog, TUTOR_OT_practice_from_video, TUTOR_PT_practice)


def register():
    course_mod.USER_FOLDERS[:] = [user_courses_dir()]
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.VIEW3D_HT_header.append(draw_header)
    for space in HOST_TYPES.values():
        _draw_handles.append((space, getattr(bpy.types, space).draw_handler_add(draw_card, (), "WINDOW", "POST_PIXEL"), "WINDOW"))
    _draw_handles.append(("SpaceView3D", bpy.types.SpaceView3D.draw_handler_add(draw_side, (), "UI", "POST_PIXEL"), "UI"))
    global _tab_handle
    _tab_handle = bpy.types.SpaceProperties.draw_handler_add(draw_tab_frame, (), "NAVIGATION_BAR", "POST_PIXEL")
    bpy.app.handlers.load_post.append(_on_load)
    bpy.app.handlers.save_pre.append(_on_save)
    bpy.app.handlers.render_complete.append(_on_render)
    note_ops(bpy.context.window_manager.operators, record=False)  # 켜기 전 조작은 '방금'이 아니다
    bpy.app.timers.register(tick, first_interval=INTERVAL, persistent=True)
    bpy.app.timers.register(_restore_open_file, first_interval=0.1)
    use_fonts(FONT_FILES)


def _restore_open_file():
    """애드온을 켤 때 이미 열려 있던 파일의 진행(켜는 순간에는 장면을 읽을 수 없어 잠시 뒤에)."""
    if _progress is None and getattr(bpy.context, "scene", None) is not None:
        restore(bpy.context)


def unregister():
    if bpy.app.timers.is_registered(tick):
        bpy.app.timers.unregister(tick)
    bpy.app.handlers.load_post.remove(_on_load)
    bpy.app.handlers.save_pre.remove(_on_save)
    if _on_render in bpy.app.handlers.render_complete:
        bpy.app.handlers.render_complete.remove(_on_render)
    for space, handle, kind in _draw_handles:
        getattr(bpy.types, space).draw_handler_remove(handle, kind)
    _draw_handles.clear()
    global _tab_handle
    if _tab_handle is not None:
        bpy.types.SpaceProperties.draw_handler_remove(_tab_handle, "NAVIGATION_BAR")
        _tab_handle = None
    for path in FONT_FILES.values():
        blf.unload(str(path))
    spotlight.hide()
    bpy.types.VIEW3D_HT_header.remove(draw_header)
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
