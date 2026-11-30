"""커리큘럼 지도(curriculum.json·curriculum_map.py)와 강사용 반 진도 표(scripts/class_report.py). Blender 없이 돈다."""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "addon" / "blender_tutor"))
sys.path.insert(0, str(ROOT / "scripts"))
import class_report  # noqa: E402
import course  # noqa: E402
import curriculum_map as cm  # noqa: E402
import hud_style  # noqa: E402
import scene_review as sr  # noqa: E402

CUR = cm.load()
CATALOG = json.loads((ROOT / "addon" / "blender_tutor" / "video_catalog.json").read_text(encoding="utf-8"))


def test_ids_unique_and_tracks_known():
    ids = [u["id"] for u in CUR["units"]]
    assert len(ids) == len(set(ids))
    tracks = {t["id"] for t in CUR["tracks"]}
    assert {u["track"] for u in CUR["units"]} <= tracks
    assert [u["id"] for u in CUR["units"] if u["track"] == "F"] == [f"F{i:02d}" for i in range(12)]


def test_every_reference_exists():
    """영상 번호는 영상 목록에, 과정 단계 이름은 실제 과정에, 갈래의 길은 단원표에 있어야 한다."""
    videos = {v["n"] for v in CATALOG["videos"]}
    units = cm.units_by_id(CUR)
    for unit in CUR["units"]:
        assert set(unit.get("videos", [])) <= videos, unit["id"]
        assert unit.get("check"), f"{unit['id']}: 점검 문장이 있어야 [했어요]를 누를 근거가 된다"
        for cid, labels in unit.get("courses", {}).items():
            have = {s["label"] for s in course.load_course(cid)["steps"]}
            assert set(labels) <= have, (unit["id"], cid, set(labels) - have)
    for b in CUR["branches"]:
        assert set(b["path"]) <= set(units), b["id"]
    assert CUR["branches"][0]["id"] == "basic"


def test_words_follow_design_terms():
    text = json.dumps(CUR, ensure_ascii=False)
    for bad in hud_style.TERMS:
        assert bad not in text, f"'{bad}' 대신 '{hud_style.TERMS[bad]}'"


def test_path_is_basics_alone_or_branch_alone_without_repeats():
    assert cm.path_for(CUR, "basic") == [f"F{i:02d}" for i in range(12)]
    assert cm.path_for(CUR, "D9") == ["C01", "C02", "D8a", "D8b"]  # 갈래를 고르면 기초는 길에 없다
    # 애니메이션 길은 키 포즈(D4a)를 리깅(C07)보다 먼저: 리깅이 무엇을 위한 것인지 알고 들어가게(CG Cookie CORE V2, Ball State)
    d4 = cm.path_for(CUR, "D4")
    assert d4.index("D4a") < d4.index("C07")
    assert cm.path_for(CUR, "없는 갈래") == cm.path_for(CUR, "basic")


def test_every_branch_has_final_task():
    """갈래 끝은 채용 과제 모양: 요구서 한 줄 + 통과 기준 2-4개, 그중 Blender가 셀 수 있는 것이 하나 이상(11_industry_requirements.md 5절)."""
    for b in CUR["branches"][1:]:
        final = b["final"]
        assert final["task"] and 2 <= len(final["pass"]) <= 4, b["id"]
        assert any(p["auto"] for p in final["pass"]), b["id"]
    assert "final" not in CUR["branches"][0] and CUR["final_common"] and CUR["final_note"]


def test_engine_bridge_only_on_branches_that_export():
    """엔진 다리(언리얼·유니티)는 '엔진으로 내보내기'(P03)를 거치는 갈래에만 붙고, Blender가 잴 것과 엔진에서 볼 것을 나눠 둔다."""
    bridge = CUR["engine_bridge"]
    branches = {b["id"]: b for b in CUR["branches"]}
    assert {"D1", "D2"} <= set(bridge["for"])
    for bid in bridge["for"]:
        assert "P03" in branches[bid]["path"], bid
    assert bridge["blender"] and bridge["engine"] and bridge["task"] and bridge["note"]


def _state(course_id, finished, complete=False, label="x", name="단계"):
    return {"course": course_id, "finished": finished, "complete": complete, "step_label": label, "step_name": name,
            "step": 1, "steps": 10}


def test_practice_progress_finishes_units_and_moves_next():
    prog = cm.new_progress()
    assert cm.next_unit(CUR, prog)["id"] == "F00"
    assert cm.action_for(cm.next_unit(CUR, prog), prog, course.course_ids()) == ("course", "sword")  # 공통 단계는 칼·방패 앞에 붙어 있다
    cm.observe(prog, _state("sword", ["view-navigate"]), now="2026-11-29T10:00:00+00:00")
    assert cm.done_units(CUR, prog) == {"F00": "auto"}
    cm.observe(prog, _state("sword", ["blade-stretch", "select-modes"]))
    assert cm.next_unit(CUR, prog)["id"] == "F02"  # F01·F04는 끝, 순서상 F02가 먼저
    finished = cm.observe(prog, _state("sword", ["guard-add", "grip-add"], complete=True))
    assert finished == "sword"
    assert cm.observe(prog, _state("sword", [], complete=True)) is None  # 같은 완료를 두 번 알리지 않는다
    assert cm.next_unit(CUR, prog)["id"] == "F03"
    # 칼 다음은 첫 사진 찍기 과정(F03), 다 하면 F03이 저절로 끝난다
    assert cm.action_for(cm.units_by_id(CUR)["F03"], prog, course.course_ids()) == ("course", "photo")
    labels = [s["label"] for s in course.load_course("photo")["steps"]]
    assert cm.observe(prog, _state("photo", labels, complete=True)) == "photo"
    assert cm.done_units(CUR, prog)["F03"] == "auto"
    assert cm.counts(CUR, prog)["F"] == (5, 12)
    # 과정이 없는 단원(F11)은 영상 → 스스로 표시
    assert cm.action_for(cm.units_by_id(CUR)["F11"], prog, course.course_ids())[0] in ("video", "self")


def test_shared_steps_count_from_either_course():
    prog = cm.new_progress()
    cm.observe(prog, _state("shield", ["join-parts", "apply-scale", "bevel-edges"]))
    assert "F07" in cm.done_units(CUR, prog)


def test_current_step_time_resets_only_when_step_changes():
    prog = cm.new_progress()
    cm.observe(prog, _state("shield", [], label="rim-inset", name="테두리"), now="2026-11-29T10:00:00+00:00")
    cm.observe(prog, _state("shield", [], label="rim-inset", name="테두리"), now="2026-11-29T10:30:00+00:00")
    assert prog["current"]["since"] == "2026-11-29T10:00:00+00:00"
    record = cm.summary(CUR, prog) | {"saved_at": "2026-11-29T10:30:00+00:00"}
    assert cm.needs_help(record, "2026-11-29T10:30:00+00:00") == "'테두리'에 30분째"
    cm.observe(prog, _state("shield", ["rim-inset"], label="boss-add"), now="2026-11-29T10:31:00+00:00")
    assert prog["current"]["since"] == "2026-11-29T10:31:00+00:00"


def test_summary_has_no_scene_content(tmp_path):
    prog = cm.new_progress() | {"learner": "학생 A"}
    rec = cm.summary(CUR, prog)
    assert set(rec) == {"version", "kind", "id", "learner", "goal", "goal_name", "done", "helped", "next", "base_done", "base_total",
                        "path_done", "path_total", "current", "last_active", "saved_at"}
    cm.write_progress(tmp_path / "p.json", prog)
    assert cm.read_progress(tmp_path / "p.json")["learner"] == "학생 A"
    assert set(cm.read_progress(tmp_path / "없음.json")) == set(cm.new_progress())


def test_class_report_from_folder_keeps_latest_per_learner(tmp_path):
    old = cm.summary(CUR, cm.new_progress() | {"learner": "학생 A", "id": "a"}) | {"saved_at": "2026-11-28T00:00:00+00:00"}
    prog = cm.new_progress() | {"learner": "학생 A", "id": "a"}
    cm.mark_self(prog, "F00")
    new = cm.summary(CUR, prog) | {"saved_at": "2026-11-29T00:00:00+00:00"}
    (tmp_path / "a1.json").write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "a2.json").write_text(json.dumps(new, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "other.json").write_text("{}", encoding="utf-8")
    records = class_report.load_records(tmp_path)
    assert len(records) == 1 and records[0]["base_done"] == 1


def test_class_report_keeps_unnamed_learners_apart(tmp_path):
    for i in range(3):
        rec = cm.summary(CUR, cm.new_progress())
        assert rec["learner"] == "이름 없음"
        (tmp_path / f"{i}.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    assert len(class_report.load_records(tmp_path)) == 3


def test_class_report_demo_renders(tmp_path):
    out = tmp_path / "r.html"
    assert class_report.main(["--demo", "-o", str(out)]) == 0
    page = out.read_text(encoding="utf-8")
    assert "예시 데이터" in page and page.count('<tr class="s">') == 6
    assert "35분째" in page and "일째 쉬는 중" in page
    assert page.count('class="c help"') == 1  # 학생 E의 F07(도우미가 대신 해 줌)
    assert hud_style.BRAND == (1, 0.65, 0.24, 1) and class_report.BRAND == "#FFA63D"  # 같은 주황


def test_needs_help_quiet_when_fine():
    now = datetime(2026, 11, 29, tzinfo=timezone.utc).isoformat()
    assert cm.needs_help({"last_active": now, "current": None, "saved_at": now}, now) is None


def _mesh(name="칼", **kw):
    return {"name": name, "scale": [1, 1, 1], "slots": 1, "empty_slots": 0, "uv": True, "open_edges": 0, "tris": 12} | kw


def _facts(*meshes, **kw):
    return {"meshes": list(meshes), "lights": 1, "camera": True, "camera_view": True, "rendered": True, "saved": True} | kw


def test_review_items_in_curriculum_are_valid():
    reviewed = [u for u in CUR["units"] if u.get("review")]
    assert {"F03", "F11", "D8a"} <= {u["id"] for u in reviewed}
    for unit in reviewed:
        for kind, value in unit["review"]:
            assert sr.item_problem(kind, value) is None, (unit["id"], kind, value)


def test_review_says_what_to_fix():
    items = [["물체 수", 3], ["배율 적용", None], ["재질", None], ["이름", None], ["저장", None]]
    good = _facts(_mesh("칼날"), _mesh("손잡이"), _mesh("끝장식"))
    assert all(r["ok"] for r in sr.review(items, good))
    bad = _facts(_mesh("Cube.001"), _mesh("손잡이", scale=[1, 1, 2.5]), _mesh("끝장식", empty_slots=1), saved=False)
    res = sr.review(items, bad)
    assert [r["ok"] for r in res] == [True, False, False, False, False]
    assert sr.headline(res).startswith("통과 1/5 · '손잡이'")
    assert "'Cube.001'" in res[3]["detail"]
    assert sr.review([["이름", None]], _facts(_mesh("내 칼")))[0]["ok"] is False  # 빈칸도 안 됨


def test_review_numbers_and_empty_scene():
    assert sr.review([["삼각형 상한", 100]], _facts(_mesh(tris=60), _mesh(tris=60)))[0]["detail"] == "지금 120개"
    assert sr.review([["닫힌 면", None]], _facts(_mesh(open_edges=4)))[0]["ok"] is False
    assert sr.review([["빛 수", 2], ["카메라", None]], _facts(_mesh(), lights=1, camera=False)) == [
        {"ok": False, "text": "빛이 2개 이상이다", "detail": "지금 1개"},
        {"ok": False, "text": "카메라가 있다", "detail": "Shift + A > Camera"}]
    assert sr.review([["재질", None]], _facts())[0]["ok"] is False  # 메시가 없으면 통과 아님
    assert sr.item_problem("모르는 것", None) and sr.item_problem("물체 수", None)


def test_review_pass_finishes_unit_apart_from_self():
    prog = cm.new_progress()
    cm.mark(prog, "F03", "review")
    cm.mark_self(prog, "F00")
    assert cm.done_units(CUR, prog) == {"F00": "self", "F03": "review"}


def test_helped_step_does_not_finish_unit_by_itself():
    """도우미가 대신 해 준 단계가 든 단원은 따라 하기로 저절로 끝나지 않고, 강사 표에 따로 보인다."""
    prog = cm.new_progress()
    cm.observe(prog, _state("sword", ["join-parts", "apply-scale", "bevel-edges"]) | {"helped": ["apply-scale"]})
    assert "F07" not in cm.done_units(CUR, prog) and cm.helped_units(CUR, prog) == ["F07"]
    assert cm.summary(CUR, prog)["helped"] == ["F07"]
    cm.mark(prog, "F07", "review")  # 작품 검사로는 끝낼 수 있다
    assert cm.done_units(CUR, prog)["F07"] == "review"


def test_do_for_me_actions_are_declarative():
    for cid in course.course_ids():
        for step in course.load_course(cid)["steps"]:
            for op in step["ops"]:
                for action in op.get("do", []):
                    assert course.do_problem(action) is None, (cid, step["label"], action)
    assert course.do_problem({"op": "__import__('os')"}) and course.do_problem({"times": 2, "prop": "__class__.x"})
    assert course.do_problem({"exec": "x"}) and course.do_problem({"select_type": "ARMATURE"})
    assert course.do_problem({"op": "object.join", "props": {}}) is None


def test_picking_a_unit_jumps_there_without_ticking_the_ones_before():
    """11-30 user: pressing a unit on the whole map goes straight to it; the skipped units stay undone."""
    cur = cm.load()
    path = cm.path_for(cur, "basic")
    prog = {"goal": "basic", "pick": path[2]}
    assert cm.next_unit(cur, prog)["id"] == path[2]
    assert not cm.done_units(cur, prog)
    assert cm.next_unit(cur, {"goal": "basic", "pick": "NOPE"})["id"] == path[0]


def test_branches_open_after_basics_and_practice_comes_last():
    """11-30 user: a new learner sees only the basics; skipping or finishing them opens the branches. Each branch runs
    basics, then its own advanced units, then its own practice units."""
    assert not cm.unlocked(CUR, {"goal": "basic"})
    assert cm.unlocked(CUR, {"goal": "basic", "unlocked": True})
    skipped = {"goal": "D1", "unlocked": True}  # [기초 건너뛰기] 뒤 갈래를 고르면 [다음]·진도 막대에 기초가 없다
    assert cm.next_unit(CUR, skipped)["track"] != "F"
    assert cm.counts(CUR, skipped)["path"] == (0, len(cm.path_for(CUR, "D1")))
    assert not any(u.startswith("F") for u in cm.path_for(CUR, "D1"))
    units = cm.units_by_id(CUR)
    for b in CUR["branches"][1:]:
        tracks = [units[u]["track"] for u in cm.path_for(CUR, b["id"])]
        assert tracks == sorted(tracks, key=lambda t: {"F": 0, "P": 2}.get(t, 1)), b["id"]


def test_picking_completed_unit_selects_it_for_replay_and_syncs_step_unit():
    """11-30: clicking a done (✓) unit on the map selects it in the curriculum card for replay, and steps map back to units."""
    prog = cm.new_progress()
    cm.observe(prog, _state("sword", ["view-navigate", "blade-stretch"], complete=True))
    assert "F01" in cm.done_units(CUR, prog)
    prog["pick"] = "F01"
    picked = cm.next_unit(CUR, prog)
    assert picked["id"] == "F01"
    assert cm.action_for(picked, prog, course.course_ids(), replay=True) == ("course", "sword")
    assert cm.unit_for_step(CUR, "sword", "blade-stretch")["id"] == "F01"
    assert cm.unit_for_step(CUR, "shield", "rim-inset")["id"] == "F06"
    # Finishing a picked unit via mark() clears pick so it moves on naturally
    prog["pick"] = "F02"
    cm.mark(prog, "F02", "self")
    assert "pick" not in prog
    # Completing a course via observe() also clears pick so next_unit() advances past the finished unit
    prog2 = cm.new_progress() | {"pick": "F03"}
    labels = [s["label"] for s in course.load_course("photo")["steps"]]
    cm.observe(prog2, _state("photo", labels, complete=True))
    assert "pick" not in prog2 and cm.next_unit(CUR, prog2)["id"] != "F03"
