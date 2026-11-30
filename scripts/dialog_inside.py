"""dialog_check.py가 Blender 안에서 돌리는 쪽(직접 부르지 않는다)."""

import importlib
import json
import subprocess
import sys
from pathlib import Path

import bpy

OUT = Path(sys.argv[sys.argv.index("--") + 1])
practice = importlib.import_module("bl_ext.user_default.blender_tutor.practice")
checks: dict[str, bool] = {}


def shot(name):
    subprocess.run(["import", "-window", "root", str(OUT / f"{name}.png")], check=False, timeout=20)


def view3d():
    win = bpy.context.window_manager.windows[0]
    area = max((a for a in win.screen.areas if a.type == "VIEW_3D"), key=lambda a: a.width * a.height)
    return win, area


def click(win, x, y):
    win.event_simulate(type="MOUSEMOVE", value="NOTHING", x=int(x), y=int(y))
    win.event_simulate(type="LEFTMOUSE", value="PRESS", x=int(x), y=int(y))
    win.event_simulate(type="LEFTMOUSE", value="RELEASE", x=int(x), y=int(y))


def button(action):
    for x0, y0, x1, y1, a in practice._ui["buttons"]:
        if a == action:
            return (x0 + x1) / 2, (y0 + y1) / 2
    return None


def inside(r, b, t=2):
    """상자 r(x0, y0, x1, y1)이 상자 b 안에 있나(t픽셀 여유)."""
    return b[0] - t <= r[0] and r[2] <= b[2] + t and b[1] - t <= r[1] and r[3] <= b[3] + t


def steps():
    win, area = view3d()
    region = next(r for r in area.regions if r.type == "WINDOW")
    # 몸풀기: 막 뜬 창의 첫 누르기는 Blender가 고르기로 받지 않았다(11-26 실행으로 확인). 따라 하기 전에 한 번 눌러 둔다
    click(win, region.x + region.width * 0.25, region.y + region.height * 0.75)
    yield 1.0
    bpy.data.objects["Cube"].select_set(True)
    with bpy.context.temp_override(window=win, area=area):
        bpy.ops.tutor.practice_start(course="sword")
    yield 1.5
    shot("01_open")
    checks["대화창이 그려지고 단추 자리가 있다"] = button("next") is not None and button("fold") is not None
    checks["누르기 받는 조작이 돈다"] = practice._clicks_running(bpy.context.window_manager)
    checks["그 조작은 '확정 전 조작'으로 치지 않는다"] = practice.snapshot(bpy.context)["busy"] is False

    area.spaces[0].show_region_ui = True
    yield 1.0
    shot("02_sidebar")
    ui = next(r for r in area.regions if r.type == "UI")
    x0s = [b[2] for b in practice._ui["buttons"] if b[4] == "fold"]
    checks["사이드바를 열어도 대화창이 사이드바 왼쪽에 있다"] = bool(x0s) and x0s[0] <= area.x + area.width - ui.width
    area.spaces[0].show_region_ui = False
    yield 1.0

    before = list(practice._progress.events)
    pt = button("next")
    click(win, *pt)
    yield 1.0
    checks["[다음 ▶]을 누르면 다음 조작으로"] = practice._progress.events[len(before):] == ["skip 0.1"]

    click(win, *button("detail"))
    yield 1.0
    shot("03_detail")
    checks["[자세히]를 누르면 대화창 모양의 자세히 카드가 열린다(사이드바는 그대로)"] = (
        practice._ui["detail"] is True and practice._ui["detail_at"] is not None and area.spaces[0].show_region_ui is False)
    click(win, *button("detail"))
    yield 1.0
    checks["[자세히 닫기]를 누르면 카드가 닫힌다"] = practice._ui["detail"] is False

    click(win, *button("fold"))
    yield 1.0
    shot("04_folded")
    checks["[접기]를 누르면 접힌다"] = practice._ui["folded"] is True and button("unfold") is not None

    r3d = area.spaces[0].region_3d  # 지금 조작(휠로 당겨 보기)을 해 새 안내가 오게
    r3d.view_distance *= 0.7
    yield 0.45
    shot("05_folded_new")  # 뛰는 중
    hopping = practice._ui["pose"]
    checks["접힌 동안 새 안내가 오면 점이 뜬다"] = practice._ui["unseen"] is True
    yield practice.HOPS * practice.HOP_SECONDS + 0.5
    shot("05b_dozing")
    checks["새 안내에 캐릭터가 뛰고, 그래도 안 보면 졸며 생각 풍선"] = (
        hopping is not None and hopping[1] == "open" and practice._ui["pose"] == (0, "doze"))

    click(win, *button("unfold"))
    yield 1.0
    shot("06_unfolded")
    checks["동그라미를 누르면 다시 펼쳐진다"] = practice._ui["folded"] is False and practice._ui["unseen"] is False

    selected = len(bpy.context.selected_objects)
    region = next(r for r in area.regions if r.type == "WINDOW")
    click(win, region.x + region.width * 0.25, region.y + region.height * 0.75)  # 대화창 밖 빈 곳
    yield 1.0
    checks["대화창 밖을 누르면 Blender가 받는다(고른 것이 풀림)"] = (selected, len(bpy.context.selected_objects)) == (1, 0)

    # 단계 끝 물음: 뒤로·계속 고치기·네. ✓는 '네'를 누른 뒤 잠깐(GPT·Gemini 평가)
    practice._progress.asking = True
    asked = [a for _, a in practice.dialog_view()["buttons"]]
    name = practice._progress.step["name"]
    yield 0.5
    shot("06a_asking")
    practice.press("yes")
    yield 0.5
    shot("06b_done_flash")
    checks["단계 끝 물음에도 [뒤로]가 있고, '네' 뒤에 초록 ✓ 앞 단계 완료"] = (
        asked == ["back", "no", "yes", "detail"] and (practice._ui["flash"] or (None,))[0] == name)

    # 가리키기(D+): 색 입히기 단계 첫 조작(빈 재질 칸 지우기). 속성 창이 다른 탭이면 탭 줄을, 재질 탭이면 − 단추를 가리킨다
    practice._progress.go_to([s["label"] for s in practice._progress.steps].index("color-parts"))
    props = next(a for a in win.screen.areas if a.type == "PROPERTIES")
    props.spaces.active.context = "OBJECT"
    yield 1.0
    shot("08_point_tab")
    checks["속성 창이 다른 탭이면 탭 줄을 가리킨다"] = practice._point["want"] == ("tab", "MATERIAL")
    props.spaces.active.context = "MATERIAL"
    yield 2.5
    shot("09_point_button")
    boxes = list(practice.spotlight.found().values())
    checks["재질 탭이면 − 단추를 찾아 캐릭터가 '왜'를 말한다"] = (
        practice._point["want"] == ("target", practice._progress.operation["menu"]) and len(boxes) == 1
        and boxes[0][0] >= props.x and bool(practice._progress.operation.get("why")))

    # 조각 작업 공간: 아래 애셋 선반(붓 줄)이 늘 겹쳐 그려진다(11-26 작업 공간 조사). 대화창이 그 위에 떠야 한다
    win.workspace = bpy.data.workspaces["Sculpting"]
    yield 2.0
    win, area = view3d()
    shelf = sum(r.height for r in area.regions if r.type in ("ASSET_SHELF", "ASSET_SHELF_HEADER") and r.height > 1)
    lowest = min((b[1] for b in practice._ui["buttons"] if area.y <= b[1] < area.y + area.height), default=None)
    shot("07_sculpting")
    checks["조각 작업 공간에서 대화창 단추가 애셋 선반 위에 있다"] = (shelf > 0 and lowest is not None
                                                          and lowest > area.y + shelf)

    # 좁은 작업 공간: UV Editing은 한 줄 대화창, Scripting은 접힌 채 시작(11-26 작업 공간 조사)
    def mine(area):
        return [b[4] for b in practice._ui["buttons"] if area.x <= b[0] < area.x + area.width and area.y <= b[1] < area.y + area.height]
    win.workspace = bpy.data.workspaces["UV Editing"]
    yield 2.0
    win, area = view3d()
    shot("10_uv_editing")
    checks["UV Editing(좁음)은 펼친 대화창"] = "next" in mine(area) or "yes" in mine(area)
    checks["작업 공간을 바꾸면 옛 화면의 단추 자리가 남지 않는다"] = set(mine(area)) == {b[4] for b in practice._ui["buttons"]}
    click(win, *button("detail"))
    yield 1.0
    shot("10b_uv_detail")
    bx0, by0, bx1, by1 = practice._ui["detail_box"] or (0, 0, 0, 0)
    checks["좁은 화면에서도 자세히 카드가 그 3D 화면 안에 들어간다"] = (
        practice._ui["detail"] is True and area.x <= bx0 and bx1 <= area.x + area.width and area.y <= by0 and by1 <= area.y + area.height)
    def kinds():
        return [i[0] for _, items in practice.detail_sections() if _ == "이 단계의 조작" for i in items]
    folded_kinds = kinds()
    paged = button("page_next") is not None
    if paged:
        click(win, *button("page_next"))
        yield 0.5
        shot("10c_uv_detail_page")
    checks["카드가 넘치면 카드 안에서 쪽을 넘긴다"] = not paged or practice._ui["detail_page"] == 1
    for _ in range(3):  # 조작 요약 줄이 있는 쪽으로
        if button("ops_open") is not None:
            break
        click(win, *(button("page_next") or button("page_first")))
        yield 0.5
    click(win, *button("ops_open"))
    yield 0.5
    checks["조작이 많으면 '그 뒤 N개 더'로 접고, 누르면 다 펼친다"] = "more_ops" in folded_kinds and "more_ops" not in kinds()
    click(win, *button("detail"))
    yield 0.5
    win.workspace = bpy.data.workspaces["Scripting"]
    yield 2.0
    win, area = view3d()
    host = practice.host_area(win.screen)
    shot("11_scripting")
    checks["Scripting(3D 화면이 읽을 수 없게 작음)은 가장 큰 글 편집기 화면에 펼친 대화창"] = (
        host.type == "TEXT_EDITOR" and "next" in mine(host) and practice._ui["dialog_box"] is not None)
    # 글 편집기를 다른 화면으로 바꾸면(읽을 만한 다른 화면이 없음) 작은 3D 화면에 접힌 채로, [자세히]는 사이드바 카드
    text = host
    text.type = "INFO"
    yield 1.0
    checks["읽을 만한 다른 화면이 없으면 작은 3D 화면에 접힌 동그라미로 시작"] = (
        practice.host_area(win.screen) == area and mine(area) == ["unfold"])
    click(win, *button("unfold"))
    yield 1.0
    click(win, *button("detail"))
    yield 1.0
    shot("11b_scripting_detail")
    ui = next(r for r in area.regions if r.type == "UI")
    checks["아주 좁은 3D 화면의 [자세히]는 빈 카드 대신 사이드바 자리에 같은 모양 카드"] = (
        practice._ui["detail"] is False and area.spaces.active.show_region_ui and ui.active_panel_category == "도우미"
        and practice._ui["folded"] and {"side_close", "next"} <= {b[4] for b in practice._ui["side_buttons"]})
    area.spaces.active.show_region_ui = False
    practice._ui["folded"] = False
    text.type = "TEXT_EDITOR"

    # 3D 화면이 없는 작업 공간(Rendering·Compositing)은 가장 큰 그림·노드 화면에 같은 대화창
    for name, label in (("Rendering", "12_rendering"), ("Compositing", "13_compositing")):
        win.workspace = bpy.data.workspaces[name]
        yield 2.0
        host = practice.host_area(win.screen)
        shot(label)
        checks[f"{name}(3D 화면 없음)은 가장 큰 {host.type} 화면에 대화창(좁으면 접힌 동그라미)"] = bool(set(mine(host)) & {"next", "yes", "unfold"})
    win.workspace = bpy.data.workspaces["Animation"]  # 3D 화면이 둘
    yield 2.0
    host = practice.host_area(win.screen)
    shot("15_animation")
    checks["3D 화면이 여럿이면 가장 큰 하나에만 대화창"] = bool(mine(host)) and len(mine(host)) == len(practice._ui["buttons"])

    # 모든 크기에서 글이 카드 밖으로 나가지 않는다: 작업 공간 6곳 × 화면 배율 2가지, 설명이 긴 색 입히기 단계에서 [자세히]를 연 채
    practice._progress.go_to([s["label"] for s in practice._progress.steps].index("color-parts"))
    practice._ui["folded"] = False
    bad, tall = [], []
    for ui_scale in (1.0, 1.5):
        bpy.context.preferences.view.ui_scale = ui_scale
        for name in ("Layout", "UV Editing", "Animation", "Scripting", "Rendering", "Compositing"):
            win.workspace = bpy.data.workspaces[name]
            practice._ui["opened"] = True  # 아주 좁아 접힌 채 시작하는 곳은 펼친 것으로
            practice._ui["detail"] = True
            practice.redraw(bpy.context)
            yield 1.5
            host = practice.host_area(win.screen)
            boxes = [b for b in (practice._ui["dialog_box"], practice._ui["detail_box"]) if b]
            area_box = (host.x, host.y, host.x + host.width, host.y + host.height)
            for b in boxes:
                if not inside(b, area_box, 0):
                    bad.append(f"{name}×{ui_scale}: 카드가 화면 밖 {b} 화면 {area_box} {[(r.type, r.y, r.height) for r in host.regions]}")
            if not boxes:
                bad.append(f"{name}×{ui_scale}: 대화창이 안 그려짐")
            region = next(r for r in host.regions if r.type == "WINDOW")
            db = practice._ui["dialog_box"]
            limit = min(region.height * 0.25, 160 * ui_scale) + 2
            if db and region.height >= 300 * ui_scale and db[3] - db[1] > limit:
                tall.append(f"{name}×{ui_scale}: 대화창 {db[3] - db[1]:.0f} > {limit:.0f}")
            for r in practice._ink["rects"]:
                if not any(inside(r, b) for b in boxes):
                    bad.append(f"{name}×{ui_scale}: 글이 카드 밖 '{r[4][:20]}'")
            shot(f"20_fit_{name.replace(' ', '_')}_{ui_scale}")
    bpy.context.preferences.view.ui_scale = 1.0
    print("FIT", bad, "TALL", tall)
    checks["대화창 높이는 3D 화면의 25%와 160 가운데 작은 것 이하(아주 낮은 화면 빼고)"] = not tall

    # 지시 글: 모든 과정의 모든 조작이 넓은 대화창(580)에서 두 줄 안에 든다
    long = []
    for cid in practice.courses():
        for step in practice.course_mod.load_course(cid)["steps"]:
            for op in step["ops"]:
                text = practice.shown_text(op.get("short") or op["say"])
                n = len(practice.wrap(text, (580 - 2 * 16 - 12), 15, practice._fonts["body"]))
                if n > 2:
                    long.append(f"{cid} {step['label']} {op['what']} {n}줄")
    print("LONG", long)
    checks["모든 조작의 대화창 지시가 넓은 대화창에서 두 줄 안"] = not long
    checks["작업 공간 6곳×배율 2가지에서 카드는 화면 안, 글은 모두 카드 안"] = not bad
    # 넘치는 카드는 다른 곳으로 보내지 않고 카드 안에서 쪽을 넘긴다(design_system.md 9절)
    sent_away = [r for r in practice._ink["rects"] if "사이드바(N)" in r[4]]
    pages = [b[4] for b in practice._ui["buttons"] if b[4] in ("page_next", "page_first")]
    checks["넘치는 자세히는 '사이드바로' 대신 카드 안 쪽 넘김"] = not sent_away and (not pages or bool(pages))
    # 파일을 열어도 대화창 글꼴이 남는다(11-26 Mac: 파일을 열고 켜면 글이 하나도 안 그려졌음)
    import blf
    path = str(OUT / "reopen.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    yield 1.0
    fid = practice._fonts["body"]
    blf.size(fid, 20)
    checks["파일을 열어도 대화창 글꼴로 글이 그려진다"] = fid != 0 and blf.dimensions(fid, "가나다")[0] > 0


def runner():
    gen = steps()

    def tick():
        try:
            return next(gen)
        except StopIteration:
            (OUT / "result.json").write_text(json.dumps({"checks": checks}, ensure_ascii=False, indent=1), encoding="utf-8")
            bpy.ops.wm.quit_blender()
            return None
    return tick


bpy.app.timers.register(runner(), first_interval=2.0, persistent=True)  # 끝의 파일 열기 뒤에도 이어지게
