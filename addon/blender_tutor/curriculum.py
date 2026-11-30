"""사이드바 '도우미' 탭의 커리큘럼 패널: 내 길 고르기, 진도 막대, 다음 할 것, 전체 지도, 강사에게 보낼 진도 파일.

따라 하기(practice.py)는 건드리지 않고 그 진행(practice.state())을 1초마다 읽어 진도에 옮긴다.
과정이 끝나면 다음 할 것을 작은 창으로 알린다. 계산은 curriculum_map.py(Blender 없이 시험).
"""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import bpy

from . import course as course_mod
from . import curriculum_map as cm
from . import hud_style as S
from . import practice
from . import scene_review as review_mod

WATCH_EVERY = 1.0
def _first_step(unit: dict, prog: dict, course_id: str) -> str:
    """The unit's first step in that course not finished yet (▶ starts there, not at the course's first step)."""
    labels = unit.get("courses", {}).get(course_id, [])
    finished = set(prog.get("courses", {}).get(course_id, {}).get("finished", []))
    return next((label for label in labels if label not in finished), labels[0] if labels else "")


_cache: dict = {"cur": None, "progress": None, "just_done": None, "review": None, "rendered": False}


@bpy.app.handlers.persistent
def _on_render(*_):
    """렌더가 끝나면(F12 등) 지금 연 파일에서 렌더를 했다고 적는다('Render Result' 그림은 늘 있어 그것으로는 못 앎)."""
    _cache["rendered"] = True


@bpy.app.handlers.persistent
def _on_load(*_):
    """다른 파일을 열거나 새 파일을 시작하면 앞 파일의 렌더는 치지 않는다."""
    _cache["rendered"] = False


PROGRESS_ENV = "BLENDER_TUTOR_PROGRESS"


def curriculum() -> dict:
    if _cache["cur"] is None:
        _cache["cur"] = cm.load()
    return _cache["cur"]


def progress_file() -> Path:
    """The learner's progress. Checks that drive Blender set BLENDER_TUTOR_PROGRESS to a temp file, so a scripted run
    never ticks units in the learner's own map (11-30: F00·F01·F04 were ticked by a Mac check)."""
    if os.environ.get(PROGRESS_ENV):
        return Path(os.environ[PROGRESS_ENV])
    try:
        return Path(bpy.utils.extension_path_user(__package__, path="", create=True)) / "progress.json"
    except (ValueError, AttributeError, OSError):
        return Path(bpy.utils.user_resource("CONFIG", path="blender_tutor", create=True)) / "progress.json"


def progress() -> dict:
    if _cache["progress"] is None:
        _cache["progress"] = cm.read_progress(progress_file())
    return _cache["progress"]


def save() -> None:
    cm.write_progress(progress_file(), progress())


def _redraw() -> None:
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def _course_name(cid: str) -> str:
    try:
        return course_mod.load_course(cid)["name"]
    except (OSError, KeyError, ValueError):
        return cid


def view() -> dict:
    """바깥 도우미 앱이 그릴 커리큘럼(outside.py가 보냄). 계산은 패널과 같은 curriculum_map 함수들."""
    cur, prog = curriculum(), progress()
    goal = cm.branch(cur, prog.get("goal", "basic"))
    c = cm.counts(cur, prog)
    nxt = cm.next_unit(cur, prog)
    done, units = cm.done_units(cur, prog), cm.units_by_id(cur)
    names = {t["id"]: t["name"] for t in cur["tracks"]}
    out = {"goal": goal["id"], "goal_name": goal["name"], "who": goal.get("who", ""),
           "goals": [{"id": b["id"], "name": b["name"]} for b in cur["branches"]
                     if b["id"] == "basic" or cm.unlocked(cur, prog)],
           "locked": not cm.unlocked(cur, prog),
           "base": list(c["F"]), "path": list(c["path"]), "learner": prog.get("learner", ""),
           "just_done": _course_name(_cache["just_done"]) if _cache["just_done"] else None,
           "review": _cache["review"], "next": None,
           "map": [{"id": uid, "name": units[uid]["name"], "track": names[units[uid]["track"]],
                    "mark": _mark(uid, done, nxt), "base": units[uid]["track"] == "F",
                    "goal": units[uid].get("goal", ""), "check": units[uid].get("check", [])} for uid in cm.path_for(cur, prog.get("goal", "basic"))]}
    if nxt is not None:
        is_done = nxt["id"] in done
        kind, value = cm.action_for(nxt, prog, course_mod.course_ids(), replay=is_done)
        out["next"] = {"id": nxt["id"], "name": nxt["name"], "goal": nxt.get("goal", ""), "check": nxt.get("check", []),
                       "action": kind, "value": value, "course_name": _course_name(value) if kind == "course" else None,
                       "review": bool(nxt.get("review")), "planned": nxt.get("planned_course"), "done": is_done,
                       "step": _first_step(nxt, prog, value) if kind == "course" else ""}
    return out


def sync_pick_to_practice(state: dict | None = None) -> bool:
    """아래 따라 하기 진행(course, step_label)이 바뀌었을 때 위 커리큘럼 카드(pick)도 같은 단원을 가리키게 맞춘다."""
    state = state if state is not None else practice.state()
    if not state or state.get("complete") or not state.get("course") or not state.get("step_label"):
        return False
    cur, prog = curriculum(), progress()
    unit = cm.unit_for_step(cur, state["course"], state["step_label"])
    if unit is None or unit["id"] not in cm.path_for(cur, prog.get("goal", "basic")):
        return False
    if prog.get("pick") == unit["id"]:
        return False
    prog["pick"] = unit["id"]
    save()
    return True


def _announce(course_id: str) -> None:
    if practice.OUTSIDE["on"]:  # 바깥 앱이 커리큘럼 카드에 '완료'를 보인다(view의 just_done)
        return
    nxt = cm.next_unit(curriculum(), progress())
    text = f"다음: {nxt['id']} {nxt['name']}" if nxt else "내 길의 단원을 모두 끝냈어요"

    def draw(menu, _context):
        menu.layout.label(text=text)
        menu.layout.label(text="☰(과정·커리큘럼)에서 이어서 해요.")

    wm = bpy.context.window_manager
    if not wm.windows:
        return
    try:
        with bpy.context.temp_override(window=wm.windows[0]):
            wm.popup_menu(draw, title=f"{_course_name(course_id)} 완료", icon="CHECKMARK")
    except (RuntimeError, TypeError) as err:  # 창이 없을 때(화면 없는 실행)
        print(f"[도우미] {text} ({err})")


def watch():
    """타이머: 따라 하기 진행을 진도에 옮긴다."""
    state = practice.state()
    if state is not None:
        if not state.get("complete") and _cache["just_done"] not in (None, state["course"]):
            _cache["just_done"] = None  # 다음 과정을 시작하면 '완료' 알림을 거둔다
        prog = progress()
        prev_step = ((prog.get("current") or {}).get("course"), (prog.get("current") or {}).get("step_label"))
        now_step = (state.get("course"), state.get("step_label"))
        before = repr(prog)
        finished = cm.observe(prog, state)
        if now_step != prev_step and now_step[0] and now_step[1]:
            sync_pick_to_practice(state)
        if repr(prog) != before:
            save()
            _redraw()
        if finished:
            _cache["just_done"] = finished
            _announce(finished)
    return WATCH_EVERY


# --- 버튼 ----------------------------------------------------------------------------------------

def _goal_items(self, context):
    return _GOAL_ITEMS


_GOAL_ITEMS: list[tuple[str, str, str]] = []  # Blender가 글을 붙잡아 두지 않아 모듈에 둔다(practice._course_items와 같은 까닭)


class TUTOR_OT_curriculum_goal(bpy.types.Operator):
    """어디까지 가고 싶은지 고른다(기초는 모든 길에 들어 있어요)"""
    bl_idname = "tutor.curriculum_goal"
    bl_label = "내 길 고르기"
    goal: bpy.props.EnumProperty(name="갈래", items=_goal_items)

    def execute(self, context):
        progress()["goal"] = self.goal
        save()
        _redraw()
        return {"FINISHED"}


class TUTOR_OT_curriculum_unlock(bpy.types.Operator):
    """기초를 건너뛰고 심화 갈래를 고를 수 있게 해요(기초 단원은 끝낸 것으로 치지 않아요)"""
    bl_idname = "tutor.curriculum_unlock"
    bl_label = "기초 건너뛰기"

    def execute(self, context):
        progress()["unlocked"] = True
        save()
        _redraw()
        return {"FINISHED"}


class TUTOR_OT_curriculum_pick(bpy.types.Operator):
    """전체 지도에서 이 단원으로 건너뛴다(완료 단원도 다시 보며, 따라 하기가 열려 있으면 같은 단원으로 옮긴다)"""
    bl_idname = "tutor.curriculum_pick"
    bl_label = "이 단원으로"
    unit: bpy.props.StringProperty()

    def execute(self, context):
        cur, prog = curriculum(), progress()
        prog["pick"] = self.unit
        unit = cm.units_by_id(cur).get(self.unit)
        if unit is not None and practice._progress is not None:
            done = cm.done_units(cur, prog)
            kind, value = cm.action_for(unit, prog, course_mod.course_ids(), replay=self.unit in done)
            if kind == "course":
                practice.start(value, context, _first_step(unit, prog, value))
        save()
        _redraw()
        return {"FINISHED"}


class TUTOR_OT_curriculum_done(bpy.types.Operator):
    """점검 문장을 모두 할 수 있으면 이 단원을 끝낸 것으로 적어요"""
    bl_idname = "tutor.curriculum_done"
    bl_label = "했어요"
    unit: bpy.props.StringProperty()

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=420, title="이 단원을 끝냈나요?")

    def draw(self, context):
        unit = cm.units_by_id(curriculum())[self.unit]
        self.layout.label(text=f"{unit['id']} {unit['name']}")
        for line in unit.get("check", []):
            self.layout.label(text="· " + line, icon="CHECKBOX_DEHLT")

    def execute(self, context):
        cm.mark_self(progress(), self.unit)
        save()
        _redraw()
        return {"FINISHED"}


def scene_facts(context) -> dict:
    """작품 검사에 쓸 장면 사실(scene_review.py의 꼴). 보이는 메시 물체만 센다."""
    import bmesh

    meshes = []
    for ob in context.scene.objects:
        if ob.type != "MESH" or not ob.visible_get():
            continue
        me = ob.data
        if ob.mode == "EDIT":
            ob.update_from_editmode()
        bm = bmesh.new()
        bm.from_mesh(me)
        open_edges = sum(1 for e in bm.edges if not e.is_manifold)
        bm.free()
        meshes.append({"name": ob.name, "scale": list(ob.scale), "slots": len(ob.material_slots),
                       "empty_slots": sum(1 for s in ob.material_slots if s.material is None),
                       "uv": bool(me.uv_layers), "open_edges": open_edges,
                       "tris": sum(len(p.vertices) - 2 for p in me.polygons)})
    lights = sum(1 for ob in context.scene.objects if ob.type == "LIGHT" and ob.visible_get())
    camera_view = any(area.spaces.active.region_3d is not None and area.spaces.active.region_3d.view_perspective == "CAMERA"
                      for window in context.window_manager.windows for area in window.screen.areas if area.type == "VIEW_3D")
    return {"meshes": meshes, "lights": lights, "camera": context.scene.camera is not None, "camera_view": camera_view,
            "rendered": _cache["rendered"],
            "saved": bool(bpy.data.filepath) and not bpy.data.is_dirty}


class TUTOR_OT_curriculum_review(bpy.types.Operator):
    """지금 장면을 재서 이 단원의 항목을 하나씩 확인해요. 모두 통과하면 단원을 끝낸 것으로 적어요"""
    bl_idname = "tutor.curriculum_review"
    bl_label = "작품 검사"
    unit: bpy.props.StringProperty()

    def execute(self, context):
        unit = cm.units_by_id(curriculum())[self.unit]
        results = review_mod.review(unit["review"], scene_facts(context))
        passed = all(r["ok"] for r in results)
        _cache["review"] = {"unit": unit["id"], "name": unit["name"], "results": results, "passed": passed}
        if passed:
            cm.mark(progress(), unit["id"], "review")
            save()
        _redraw()
        self.report({"INFO"}, f"{unit['id']} {review_mod.headline(results)}")
        return {"FINISHED"}


class TUTOR_OT_curriculum_learner(bpy.types.Operator):
    """강사에게 보낼 진도 파일에 들어갈 이름"""
    bl_idname = "tutor.curriculum_learner"
    bl_label = "내 이름"
    name: bpy.props.StringProperty(name="이름")

    def invoke(self, context, event):
        self.name = progress().get("learner", "")
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        progress()["learner"] = self.name.strip()
        save()
        return {"FINISHED"}


class TUTOR_OT_curriculum_export(bpy.types.Operator):
    """강사에게 보낼 진도 파일을 홈 폴더에 저장하고 폴더를 열어요(진도만 담고 작업 파일은 담지 않아요)"""
    bl_idname = "tutor.curriculum_export"
    bl_label = "진도 파일 저장"

    def execute(self, context):
        record = cm.summary(curriculum(), progress())
        folder = Path.home() / "Blender_도우미_진도"
        name = record["learner"].replace("/", "_").replace("\\", "_")
        path = folder / f"진도_{name}_{date.today().isoformat()}.json"
        cm.write_progress(path, record)
        bpy.ops.wm.path_open(filepath=str(folder))
        self.report({"INFO"}, f"저장했어요: {path}")
        return {"FINISHED"}


# --- 패널 ----------------------------------------------------------------------------------------

def _mark(uid: str, done: dict, nxt: dict | None) -> str:
    if uid in done:
        return "✓"
    return "▶" if nxt and nxt["id"] == uid else "·"


def _draw_review(layout) -> None:
    """마지막 작품 검사 결과: 한 줄 요약 + 항목마다 통과(✓)·못 통과(까닭)."""
    rv = _cache["review"]
    if not rv:
        return
    box = layout.box()
    box.label(text=f"{rv['unit']} 작품 검사" + (": 통과!" if rv["passed"] else ""), icon="CHECKMARK" if rv["passed"] else "VIEWZOOM")
    if rv["passed"]:
        box.label(text="이 단원을 끝냈어요. 다음 단원으로 넘어가요.")
    box.label(text=review_mod.headline(rv["results"]))
    for r in rv["results"]:
        box.label(text=r["text"], icon="CHECKMARK" if r["ok"] else "CANCEL")
        if not r["ok"] and r["detail"]:
            box.label(text="     " + r["detail"])


class TUTOR_PT_curriculum(bpy.types.Panel):
    bl_label = "커리큘럼"
    bl_idname = "TUTOR_PT_curriculum"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = S.TAB
    bl_order = 10

    @classmethod
    def poll(cls, context):
        return not practice.OUTSIDE["on"]

    def draw(self, context):
        cur, prog = curriculum(), progress()
        layout = self.layout
        goal = cm.branch(cur, prog.get("goal", "basic"))
        row = layout.row(align=True)
        row.label(text="내 길", icon="TRACKING")
        row.operator_menu_enum("tutor.curriculum_goal", "goal", text=f"기초 → {goal['name']}" if goal["id"] != "basic" else "기초만")
        layout.label(text=goal["who"])
        c = cm.counts(cur, prog)
        layout.progress(factor=c["F"][0] / c["F"][1], type="BAR", text=f"기초 {c['F'][0]}/{c['F'][1]}")
        if goal["id"] != "basic":
            layout.progress(factor=c["path"][0] / c["path"][1], type="BAR", text=f"내 길 전체 {c['path'][0]}/{c['path'][1]}")

        nxt = cm.next_unit(cur, prog)
        box = layout.box()
        if _cache["just_done"]:
            box.label(text=f"{_course_name(_cache['just_done'])} 완료. 이어서 할 것:", icon="CHECKMARK")
        else:
            box.label(text="다음 할 것", icon="FORWARD")
        if nxt is None:
            box.label(text="내 길의 단원을 모두 끝냈어요.")
        else:
            box.label(text=f"{nxt['id']} {nxt['name']}")
            box.label(text=nxt["goal"])
            kind, value = cm.action_for(nxt, prog, course_mod.course_ids())
            if kind == "course":
                box.operator("tutor.practice_start", text=f"따라 하기: {_course_name(value)}", icon="PLAY").course = value
            elif kind == "video":
                box.operator("tutor.video_open", text="이 단원 영상 보기", icon="FILE_MOVIE").n = value
            if nxt.get("planned_course"):
                box.label(text=f"따라 하기 '{nxt['planned_course']}'는 준비 중이에요.", icon="INFO")
            if nxt.get("review"):
                box.operator("tutor.curriculum_review", text="작품 검사", icon="VIEWZOOM").unit = nxt["id"]
            box.operator("tutor.curriculum_done", text="했어요", icon="CHECKMARK").unit = nxt["id"]
        _draw_review(layout)

        row = layout.row(align=True)
        row.operator("tutor.curriculum_learner", text=prog.get("learner") or "내 이름", icon="USER")
        row.operator("tutor.curriculum_export", icon="EXPORT")


class TUTOR_PT_curriculum_map(bpy.types.Panel):
    bl_label = "전체 지도"
    bl_idname = "TUTOR_PT_curriculum_map"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = S.TAB
    bl_parent_id = "TUTOR_PT_curriculum"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        cur, prog = curriculum(), progress()
        done, nxt = cm.done_units(cur, prog), cm.next_unit(cur, prog)
        units = cm.units_by_id(cur)
        path = cm.path_for(cur, prog.get("goal", "basic"))
        names = {t["id"]: t["name"] for t in cur["tracks"]}
        track = None
        col = self.layout.column(align=True)
        for uid in path:
            unit = units[uid]
            if unit["track"] != track:
                track = unit["track"]
                col.label(text=names[track], icon="BOOKMARKS")
            col.label(text=f"   {_mark(uid, done, nxt)} {uid} {unit['name']}")
        final = cm.branch(cur, prog.get("goal", "basic")).get("final")
        if final:
            box = self.layout.box()
            box.label(text="마지막 과제 (채용 과제 모양)", icon="FILE_TICK")
            box.label(text=final["task"])
            for item in final["pass"]:  # 눈 아이콘 = Blender가 확인, 사람 아이콘 = 스스로 확인
                box.label(text=item["text"], icon="HIDE_OFF" if item["auto"] else "USER")
            box.label(text="눈 표시는 Blender가 잴 항목이에요(준비 중).")
            bridge = cur.get("engine_bridge", {})
            if prog.get("goal") in bridge.get("for", []):
                box.label(text="엔진 다리 (언리얼·유니티)", icon="EXPORT")
                box.label(text=bridge["task"])
                for line in bridge["blender"]:
                    box.label(text=line, icon="HIDE_OFF")
                box.label(text="엔진에서 볼 것")
                for line in bridge["engine"]:
                    box.label(text=line, icon="USER")
                box.label(text=bridge["note"], icon="INFO")
            box.label(text="모든 갈래 공통")
            for line in cur.get("final_common", []):
                box.label(text=line, icon="DOT")
            box.label(text=cur.get("final_note", ""), icon="INFO")


CLASSES = (TUTOR_OT_curriculum_goal, TUTOR_OT_curriculum_unlock, TUTOR_OT_curriculum_pick, TUTOR_OT_curriculum_done, TUTOR_OT_curriculum_review, TUTOR_OT_curriculum_learner, TUTOR_OT_curriculum_export,
           TUTOR_PT_curriculum, TUTOR_PT_curriculum_map)


def register():
    _GOAL_ITEMS[:] = [(b["id"], b["name"], b["who"]) for b in curriculum()["branches"]]
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.app.timers.register(watch, first_interval=WATCH_EVERY, persistent=True)
    bpy.app.handlers.render_complete.append(_on_render)
    bpy.app.handlers.load_post.append(_on_load)


def unregister():
    if bpy.app.timers.is_registered(watch):
        bpy.app.timers.unregister(watch)
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
    for handlers, fn in ((bpy.app.handlers.render_complete, _on_render), (bpy.app.handlers.load_post, _on_load)):
        if fn in handlers:
            handlers.remove(fn)
    _cache.update(cur=None, progress=None, just_done=None, review=None, rendered=False)
