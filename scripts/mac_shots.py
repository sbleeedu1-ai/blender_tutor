"""Mac 실제 화면 확인: 설치된 확장으로 따라 하기 주요 상태를 screencapture로 남기고 저장 없이 닫는다.

실행: Blender /tmp/bt_empty.blend --python scripts/mac_shots.py  (사용자 설정 그대로. 파일을 주고 열면 시작 화면이 대화창을 가리지 않는다.
빈 파일은 Blender -b --python-expr "import bpy; bpy.ops.wm.save_as_mainfile(filepath='/tmp/bt_empty.blend')"로 만든다)
찍는 동안(약 25초) 화면을 바꾸지 않는다(미션 컨트롤 등이 함께 찍힌다)
결과: OUT 폴더에 1_dialog.png … 8_scripting_side.png 와 info.txt(배율·단추 자리), 실패하면 error.txt
"""
import importlib
import subprocess

import bpy

practice = importlib.import_module("bl_ext.user_default.blender_tutor.practice")
OUT = "/Volumes/mac_ssd/proj/v2_transfer/mac_check_1126b/"
log = []


def shot(name):
    subprocess.run(["screencapture", "-x", OUT + name + ".png"], timeout=20)


def view3d(win):
    return max((a for a in win.screen.areas if a.type == "VIEW_3D"), key=lambda a: a.width * a.height)


def redraw(win):
    for a in win.screen.areas:
        a.tag_redraw()


def workspace(english, *has):
    """작업 공간을 이름으로 찾고, 없으면(한국어로 이름 번역을 켠 Blender: 'UV 편집함' 등) has 화면 종류(ui_type)를 모두 가진 것."""
    if english in bpy.data.workspaces:
        return bpy.data.workspaces[english]
    return next(w for w in bpy.data.workspaces for sc in w.screens if set(has) <= {a.ui_type for a in sc.areas})


def press(win, action):
    with bpy.context.temp_override(window=win, screen=win.screen, area=view3d(win)):
        practice.press(action)
    redraw(win)


def steps():
    yield 3.0
    win = bpy.context.window_manager.windows[0]
    if "Cube" in bpy.data.objects:
        bpy.data.objects["Cube"].select_set(True)
    with bpy.context.temp_override(window=win, area=view3d(win)):
        bpy.ops.tutor.practice_start(course="sword")
    yield 1.5
    practice._progress.go_to(5)
    redraw(win)
    yield 1.5
    shot("1_dialog")
    press(win, "next")
    yield 1.0
    shot("2_next_op")
    press(win, "detail")
    yield 1.5
    shot("3_detail")
    press(win, "detail")
    practice._progress.op = len(practice._progress.step["ops"])
    practice._progress.asking = True
    redraw(win)
    yield 1.5
    shot("4_asking")
    press(win, "yes")
    yield 0.8
    shot("5_done_flash")
    log.append(("buttons_layout", list(practice._ui["buttons"])))
    win.workspace = workspace("UV Editing", "UV", "VIEW_3D")
    yield 2.0
    press(win, "detail")
    yield 1.5
    shot("6_uv_detail")
    log.append(("uv_detail", practice._ui["detail"], practice._ui["narrow"], practice._ui["side"]))
    press(win, "side_close" if practice._ui["side"] else "detail")  # 좁으면 사이드바 카드로 열렸다
    win.workspace = workspace("Scripting", "CONSOLE", "TEXT_EDITOR", "VIEW_3D")
    yield 2.0
    shot("7_scripting_folded")
    press(win, "unfold")
    yield 1.0
    press(win, "detail")
    yield 2.0
    shot("8_scripting_side")
    log.append(("scripting_side", practice._ui["side"], [b[4] for b in practice._ui["side_buttons"]]))
    p = bpy.context.preferences
    log.append(("prefs", p.view.ui_scale, p.system.pixel_size, bpy.app.version_string, [win.width, win.height]))
    with open(OUT + "info.txt", "w") as f:
        f.write("\n".join(repr(x) for x in log))


gen = steps()


def tick():
    try:
        return next(gen)
    except StopIteration:
        bpy.ops.wm.quit_blender()
        return None
    except Exception as e:  # 확인용 스크립트: 실패를 남기고 닫는다(Blender가 열린 채 남지 않게)
        with open(OUT + "error.txt", "w") as f:
            f.write(repr(e))
        bpy.ops.wm.quit_blender()
        return None


bpy.app.timers.register(tick, first_interval=1.0)
