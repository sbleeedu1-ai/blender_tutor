"""영상 → 따라 하기 과정 변환(video_course.py). Blender 없이 돈다.

자막은 이 시험을 위해 새로 쓴 가짜 글이다(실제 영상 자막은 저장소에 넣지 않는다, AGENTS.md '새면 안 되는 것').
"""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "addon" / "blender_tutor"))
import course  # noqa: E402
import video_course as vc  # noqa: E402

URL = "https://www.youtube.com/watch?v=abcdefghijk"

# 한 줄에 시각과 화면 읽기 글('2초')이 함께 오는 꼴(내장 브라우저에서 읽은 '스크립트 표시' 꼴과 같음)
EN = """0:00 0초 Hi, today we learn the basics in Blender 4.1.
0:05 5초 Use the wheel of your mouse to zoom in on the cube.
0:12 12초 Hold the middle mouse button and drag to orbit around.
0:20 20초 Now press shift A and add a UV sphere.
0:31 31초 Press G then Z to lift it up a bit.
0:40 40초 Next press R then X and type 90.
0:55 55초 Then I turn on auto smooth in the data tab.
1:30 1분 30초 Okay, pause the video and have a go at that.
2:10 2분 10초 Press S to scale it down and you are done.
"""

# 시각이 따로 한 줄이고, 그다음 줄에 화면 읽기 글이 오는 꼴
KO = """0:00
0초
블렌더 4.0 기초입니다 오늘은 큐브로 시작해요
0:08
8초
마우스 휠을 굴려서 확대해 주시고요
0:15
15초
탭을 눌러 편집 모드로 들어갑니다
0:24
24초
면 선택 모드로 바꾸고 E 눌러서 익스트루드 해 줍니다
0:40
40초
[음악]
0:44
44초
솔리디파이 모디파이어를 넣어서 두께를 줍니다
"""


def test_parse_both_copy_shapes():
    en = vc.parse_transcript(EN)
    assert en[0] == (0, "Hi, today we learn the basics in Blender 4.1.")
    assert en[-1][0] == 130
    ko = vc.parse_transcript(KO)
    assert [t for t, _ in ko] == [0, 8, 15, 24, 44]  # '[음악]'만 있는 줄은 빠짐, '8초' 같은 화면 읽기 글도 빠짐
    assert ko[1][1] == "마우스 휠을 굴려서 확대해 주시고요"
    assert vc.parse_transcript("시각 없는 그냥 글") == []
    assert vc.parse_transcript("1:02:03 long video")[0][0] == 3723


def test_video_id_forms():
    assert vc.video_id(URL) == "abcdefghijk"
    assert vc.video_id("https://youtu.be/abcdefghijk?t=3") == "abcdefghijk"
    assert vc.video_id("https://www.youtube.com/shorts/abcdefghijk") == "abcdefghijk"
    assert vc.video_id("https://example.com/watch?v=x") is None


def test_version_detection_and_comparison():
    assert vc.detect_version("Blender 5 Complete Beginners Guide") == (5, None)
    assert vc.detect_version("", "", "블렌더 4.0 기초") == (4, 0)
    assert vc.detect_version("make a sword", "") is None  # 날짜 따위로 짐작하지 않음
    assert vc.older_than((4, 0), (4, 2)) is True
    assert vc.older_than((5, None), (5, 0)) is False  # "Blender 5"는 5.0 이상
    assert vc.older_than((5, None), (5, 1)) is None
    assert vc.older_than(None, (4, 2)) is None


def test_english_course_detects_known_operations():
    c = vc.build_course(URL, EN, "Basics")
    ops = [o for s in c["sections"][0]["steps"] for o in s["ops"]]
    by_rule = {o["rule"]: o for o in ops}
    assert by_rule["view-zoom"]["detect"] == [["화면", "확대"]]
    assert by_rule["view-orbit"]["detect"] == [["화면", "돌림"]]
    assert by_rule["add-sphere"]["detect"] == [["물체 수 늘어남", 1], ["새 물체 꼴", "구"]]
    assert by_rule["move"]["detect"] == [["위치 바뀜", "Z"]]  # "G then Z"
    assert by_rule["rotate"]["detect"] == [["회전 바뀜", "X"]]
    assert by_rule["scale"]["detect"] == [["방금 조작", "transform.resize"]]  # 축 없음
    assert by_rule["challenge"]["detect"] == []  # 과제는 [다음]으로
    assert by_rule["move"]["video"] == f"{URL}&t=31s"
    assert c["auto"]["checked"] == sum(1 for o in ops if o["detect"]) and c["auto"]["total"] == len(ops)
    assert c["source"]["version"] == "Blender 4.1"


def test_old_video_gets_version_card_new_one_does_not():
    old = vc.build_course(URL, EN, "Basics")
    hints = [h for s in old["sections"][0]["steps"] for h in s["hints"]]
    assert any("Auto Smooth" in h and "4.1 → 5.2" in h for h in hints) is False  # 4.1 영상은 4.1 변경을 이미 담음
    older = vc.build_course(URL, EN.replace("Blender 4.1", "Blender 3.6"), "Basics")
    hints = [h for s in older["sections"][0]["steps"] for h in s["hints"]]
    assert any("Auto Smooth" in h and "3.6 → 5.2" in h for h in hints)
    unknown = vc.build_course(URL, EN.replace("in Blender 4.1", ""), "Basics")
    hints = [h for s in unknown["sections"][0]["steps"] for h in s["hints"]]
    assert any("영상이 5.x 전이면" in h for h in hints)


def test_korean_course():
    c = vc.build_course(URL, KO, "")
    rules = [o["rule"] for s in c["sections"][0]["steps"] for o in s["ops"]]
    assert rules[:4] == ["view-zoom", "edit-mode", "select-face", "extrude"]
    assert "mod-solidify" in rules
    assert c["source"]["version"] == "Blender 4.0"


def test_course_loads_and_runs_through_progress(tmp_path):
    """만든 과정을 사용자 폴더에 두면 기본 과정과 함께 읽히고, 진행이 감지대로 넘어간다."""
    made = vc.build_course(URL, EN, "Basics", stage="0. 기초 + 5.x 적응")
    (tmp_path / f"{made['id']}.json").write_text(json.dumps(made, ensure_ascii=False), encoding="utf-8")
    course.USER_FOLDERS[:] = [tmp_path]
    try:
        assert made["id"] in course.course_ids() and "sword" in course.course_ids()
        loaded = course.load_course(made["id"])
    finally:
        course.USER_FOLDERS.clear()
    p = course.Progress(loaded)
    view = {"distance": 10.0, "rotation": [1, 0, 0, 0], "center": [0, 0, 0]}
    base = {"mode": "OBJECT", "objects": 3, "selected": 1, "active": None, "view": view, "op_seq": 0, "last_op": None, "busy": False}
    p.on_state(base)
    assert p.operation["rule"] == "view-zoom"
    p.on_state({**base, "view": {**view, "distance": 6.0}})
    assert p.operation["rule"] == "view-orbit"


def test_every_rule_is_well_formed():
    ids = [r["id"] for r in vc.RULES]
    assert len(ids) == len(set(ids))
    for r in vc.RULES:
        for kind, value in r.get("detect", []):
            assert course.condition_problem(kind, value) is None, r["id"]
        if "axis" in r:
            for axis in "XYZ":
                assert course.condition_problem(r["axis"], axis) is None
        assert vc._plain(r["say"].format(t="1:00", ax="X")).endswith("요."), r["id"]


def test_nothing_known_is_refused():
    with pytest.raises(ValueError):
        vc.build_course(URL, "0:00 hello and welcome\n0:05 thanks for watching")
    with pytest.raises(ValueError):
        vc.build_course("https://example.com", EN)


def test_catalog_is_well_formed():
    data = json.loads((ROOT / "addon/blender_tutor/video_catalog.json").read_text(encoding="utf-8"))
    assert len(data["videos"]) == 42
    for v in data["videos"]:
        assert v["stage"] in data["stages"]
        assert v["playlist"] or vc.video_id(v["url"]), v["n"]
    stages = {c.get("stage") for c in (course.load_course(cid) for cid in course.course_ids())}
    assert stages <= set(data["stages"]) | {None, ""}


def test_no_transcript_text_in_course():
    """안내 글은 규칙표의 우리 말뿐이고 자막 문장을 옮기지 않는다."""
    c = vc.build_course(URL, EN, "Basics")
    shown = json.dumps(c["sections"], ensure_ascii=False)
    for _, line in vc.parse_transcript(EN):
        assert line not in shown


def test_sparse_video_is_told_honestly():
    """노드 영상처럼 자막에서 조작을 거의 못 뽑으면 과정 소개에 그렇다고 적는다."""
    text = "0:00 Blender 4.0 node tutorial\n1:00 add a solidify modifier\n5:00 connect the nodes like this\n9:00 done"
    c = vc.build_course(URL, text)
    assert c["auto"]["sparse"] and "적어요" in c["summary"]
    assert not vc.build_course(URL, EN)["auto"]["sparse"]
