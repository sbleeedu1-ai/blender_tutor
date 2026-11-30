"""Helper app parts that need no Blender, keys or display."""

import json
import socket
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from app.chat import KEEP_TURNS, Conversation, append_log, data_dir, linkify, log_record, stage
from app.receiver import TOKEN_HEADER, start_receiver


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def receiver():
    got = []
    port = free_port()
    server = start_receiver(port, "secret", got.append)
    yield port, got
    server.shutdown()
    server.server_close()


def post(port, body, token="secret", path="/state"):
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers={TOKEN_HEADER: token})
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.status


def test_receiver_accepts_right_token(receiver):
    port, got = receiver
    assert post(port, {"mode": "OBJECT", "file": "a.blend"}) == 200
    assert got == [{"mode": "OBJECT", "file": "a.blend"}]


@pytest.mark.parametrize("token,body,path,code", [
    ("wrong", {"mode": "OBJECT"}, "/state", 403),
    ("", {"mode": "OBJECT"}, "/state", 403),
    ("secret", b"not json", "/state", 400),
    ("secret", [1, 2], "/state", 400),
    ("secret", {"mode": "OBJECT"}, "/other", 404),
])
def test_receiver_denies(receiver, token, body, path, code):
    port, got = receiver
    with pytest.raises(urllib.error.HTTPError) as e:
        post(port, body, token, path)
    assert e.value.code == code and got == []


def test_history_keeps_last_turns_and_resets_on_other_file():
    c = Conversation()
    assert not c.set_state({"file": "sword.blend"})
    for i in range(5):
        c.add(f"q{i}", f"a{i}")
    assert [h["q"] for h in c.history] == [f"q{i}" for i in range(5 - KEEP_TURNS, 5)]
    assert not c.set_state({"file": "sword.blend", "mode": "EDIT_MESH"})  # same file: keep going
    assert len(c.history) == KEEP_TURNS
    assert c.set_state({"file": "shield.blend"})  # another file: start over
    assert c.history == [] and c.state["file"] == "shield.blend"


def test_log_line_shape(tmp_path):
    path = tmp_path / "deep" / "feedback.jsonl"
    for verdict in ("solved", "not_solved"):
        append_log(path, log_record("면이 안 보여요", "답", {"mode": "OBJECT"}, verdict, {"first_text": 1.2}, 0.0021))
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert [line["verdict"] for line in lines] == ["solved", "not_solved"]
    assert set(lines[0]) == {"time", "question", "answer", "state", "verdict", "timings", "dollars"}
    assert lines[0]["question"] == "면이 안 보여요" and lines[0]["timings"] == {"first_text": 1.2}


def test_data_dir_per_platform():
    home = Path("/home/u")
    assert data_dir("darwin", {}, home) == home / "Library/Application Support/BlenderTutor"
    assert data_dir("win32", {"APPDATA": "C:/AppData"}, home) == Path("C:/AppData/BlenderTutor")
    assert data_dir("linux", {}, home) == home / ".local/share/blender-tutor"


def test_stage_text():
    assert stage(None, True) == "작업 상태 읽음 → 설명서 찾는 중…"
    assert stage({"terms": 0.5}, True) == "작업 상태 읽음 → 설명서 찾는 중…"
    assert stage({"terms": 0.5, "embedded": 0.8}, True) == "작업 상태 읽음 → 설명서 찾는 중 → 답 쓰는 중…"
    assert stage(None, False) == "설명서 찾는 중…"


def test_linkify_bare_urls_only():
    url = "https://docs.blender.org/manual/en/5.2/modeling/modifiers/generate/mirror.html"
    assert linkify(f"근거: {url}.") == f"근거: <{url}>."
    for done in (f"<{url}>", f"[Mirror]({url})", f"`{url}`"):
        assert linkify(done) == done


def test_answer_system_prompt_identifies_this_addon():
    """Mac fix 6: answer system prompt explains that '이 애드온/도우미' refers to the assistant itself."""
    prompt = (Path(__file__).resolve().parent.parent / "engine/prompts/answer_system.md").read_text(encoding="utf-8")
    assert "이 애드온" in prompt and "이 도우미" in prompt and "블렌더 첫걸음 도우미" in prompt


def test_recommend_course_zero_api_from_curriculum():
    """Mac fix 7: learning-direction questions recommend one curriculum course (first basic course if basics unfinished;
    matching branch after basics) without any API call, and skip normal troubleshooting questions."""
    from app.chat import append_recommendation, recommend_course

    # Basics unfinished -> always recommend first basic course (F00 sword)
    unfinished = {"base": [0, 12], "locked": True, "goal": "basic"}
    for q in ("뭐부터 하면 좋을까요", "연습 과정 있을까요", "애니메이션 배우고 싶어요"):
        rec = recommend_course(q, unfinished)
        assert rec is not None, q
        assert rec["action"] == "start" and rec["course"] == "sword" and rec["unit"] == "F00"
        assert "검 만들기" in rec["line"] and "F00" not in rec["line"]
    # Mentioning animation still notes the animation branch before basics
    rec_anim = recommend_course("애니메이션 배우고 싶어요", unfinished)
    assert "애니메이션" in rec_anim["line"] and "F00" not in rec_anim["line"]

    # Basics finished + animation question -> recommend D4 first unit (D4a), hiding internal unit ID from user-facing text
    finished = {"base": [12, 12], "locked": False, "goal": "basic"}
    rec_done = recommend_course("애니메이션 배우고 싶어요", finished)
    assert rec_done is not None and rec_done["action"] == "branch"
    assert rec_done["goal"] == "D4" and rec_done["unit"] == "D4a"
    assert "D4a" not in rec_done["line"] and "D4a" not in rec_done["name"]
    # More specific multi-word keywords must win over shorter substrings ("조각 출력" -> D9, "애니 배경" -> D11)
    assert recommend_course("조각 출력 배우고 싶어요", finished)["goal"] == "D9"
    assert recommend_course("애니 배경 배우고 싶어요", finished)["goal"] == "D11"

    # Regular troubleshooting question -> no course recommendation
    assert recommend_course("미러 모디파이어 가운데가 벌어져요", unfinished) is None
    assert recommend_course("애니메이션 키프레임이 안 찍혀요", unfinished) is None

    # append_recommendation places the line before trailing '근거:'
    merged = append_recommendation("먼저 기본 조작부터 익혀 보세요.\n\n근거: 없음", rec_anim)
    assert merged.index(rec_anim["line"]) < merged.index("근거: 없음")
