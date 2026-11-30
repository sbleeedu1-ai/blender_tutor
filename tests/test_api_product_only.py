"""11-30 user: "API 는 이거에만 쓰게끔" — the API pays for the product's answer path only (the engine's answer, its
search terms, embeddings). Translating, grading, menu reading and proxy answers are subscription work, with no
option to send them to the API (that day nine bench runs graded on the API spent $2.68 of $3.36 there)."""

import re
from pathlib import Path

import pytest

from bench import budget, evaluate
from bench import run as run_mod
from engine import spend
from tests.test_spend import FakeAnthropic

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(spend, "LOG", tmp_path / "spend.jsonl")
    monkeypatch.setattr(spend.anthropic, "Anthropic", FakeAnthropic)
    return spend.anthropic_client()


def test_a_paid_call_from_outside_engine_is_refused(client):
    with pytest.raises(PermissionError, match="answer path"):
        client.messages.create(model="claude-opus-5-5", max_tokens=1, messages=[])
    with pytest.raises(PermissionError, match="answer path"):
        client.messages.stream(model="claude-sonnet-5-5", max_tokens=1, messages=[])
    assert client.calls == [] and not spend.LOG.exists()


def test_a_paid_call_from_engine_goes_through(client):
    code = compile('client.messages.create(model="claude-sonnet-5-5", max_tokens=1, messages=[])',
                   str(spend.PRODUCT / "answer.py"), "exec")
    exec(code, {"client": client})
    assert len(client.calls) == 1 and spend.LOG.exists()


def test_no_code_outside_engine_calls_a_model():
    call = re.compile(r"messages\.(create|stream)\(|embeddings\.create\(")
    bad = [p.relative_to(ROOT).as_posix() for d in ("bench", "scripts", "app", "addon")
           for p in (ROOT / d).rglob("*.py") if call.search(p.read_text(encoding="utf-8"))]
    assert not bad, f"model calls outside engine/ (the API is for the answer path only): {bad}"


def test_every_measurement_grades_on_the_subscription():
    with pytest.raises(SystemExit):  # no --offline: there is no API grading to fall back on
        evaluate.main(["D01", "--set", "dev2", "--expect", "x"])


def test_only_the_engines_answers_are_estimated_as_paid():
    assert budget.estimate(10, engine_answers=False) == 0
    assert budget.estimate(10, engine_answers=True) == 10 * budget.PER_QUESTION["answer"]


def test_an_unread_menu_picture_waits_for_a_worker(tmp_path, monkeypatch):
    png = tmp_path / "menu_00.png"
    png.write_bytes(b"not a real picture")
    monkeypatch.setattr(run_mod, "MENU_DIR", None)
    with pytest.raises(run_mod.MenuPending, match="no worker folder"):
        run_mod.worker_reading(png, "menu", "list:abc")
    folder = tmp_path / "w"
    monkeypatch.setattr(run_mod, "MENU_DIR", folder)
    with pytest.raises(run_mod.MenuPending):
        run_mod.worker_reading(png, "menu", "list:abc")
    assert (folder / "list_abc.png").read_bytes() == png.read_bytes()
    assert (folder / "list_abc.in.md").read_text(encoding="utf-8") == run_mod.READ_PROMPTS["menu"]
    (folder / "list_abc.out.txt").write_text('Here: ["Mesh > Clean Up > Merge by Distance"]', encoding="utf-8")
    assert run_mod.worker_reading(png, "menu", "list:abc") == ["Mesh > Clean Up > Merge by Distance"]
