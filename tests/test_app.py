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
