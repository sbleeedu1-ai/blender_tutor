"""decisions.json is the work intake: every item the user decided, with its status (AGENTS.md '일감 목록').
An item never vanishes and its words never change: dropping one is a status with the user's words in note."""

import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "decisions.json"
STATUS = {"todo", "doing", "done", "dropped", "proposal"}  # proposal: found to be an AI proposal, not a user decision
KEYS = {"id", "date", "what", "source", "status", "where"}


def items(text: str) -> list[dict]:
    return json.loads(text)["items"]


def problems(old: list[dict], new: list[dict]) -> list[str]:
    """What is wrong with new, given what was recorded before (old)."""
    why = []
    ids = [i.get("id") for i in new]
    if len(ids) != len(set(ids)):
        why.append("an id appears twice")
    for i in new:
        if not KEYS <= i.keys():
            why.append(f"{i.get('id')}: missing {sorted(KEYS - i.keys())}")
            continue
        if not re.fullmatch(r"D\d{3,}", i["id"]) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", i["date"]):
            why.append(f"{i['id']}: id must look like D001 and date like 2026-11-30")
        if i["status"] not in STATUS:
            why.append(f"{i['id']}: status must be one of {sorted(STATUS)}")
        if not i["what"].strip():
            why.append(f"{i['id']}: 'what' is empty")
        if i["status"] == "done" and not i["where"].strip():
            why.append(f"{i['id']}: done, but 'where' does not say which file or PR holds it")
        if i["status"] == "proposal" and "제안" not in i.get("note", ""):
            why.append(f"{i['id']}: proposal without 'note' saying whose proposal it was and where")
        if i["status"] == "dropped" and "사용자" not in i.get("note", ""):
            why.append(f"{i['id']}: dropped without the user's words in 'note' (only the user drops a decision)")
    now = {i.get("id"): i for i in new}
    for i in old:
        if i["id"] not in now:
            why.append(f"{i['id']} was removed: set status 'dropped' with the user's words in note instead")
        elif now[i["id"]].get("what") != i["what"]:
            why.append(f"{i['id']}: 'what' was rewritten: drop it with the user's words and add a new item")
    return why


def test_the_file_is_well_formed():
    assert problems([], items(FILE.read_text(encoding="utf-8"))) == []


def test_no_item_vanished_or_was_reworded():
    """Against the last commit (local edits) and its parent (what a PR or push changed), like the ledger."""
    now = items(FILE.read_text(encoding="utf-8"))
    for ref in ("HEAD", "HEAD^1"):
        before = subprocess.run(["git", "show", f"{ref}:decisions.json"], cwd=ROOT, capture_output=True, text=True,
                                encoding="utf-8")
        if before.returncode == 0:  # else the file did not exist yet there
            assert problems(items(before.stdout), now) == [], ref


def test_the_rules_catch_what_they_should():
    a = {"id": "D001", "date": "2026-11-30", "what": "x", "source": "s", "status": "todo", "where": ""}
    assert problems([a], []) == ["D001 was removed: set status 'dropped' with the user's words in note instead"]
    assert problems([a], [a | {"what": "y"}])[0].startswith("D001: 'what' was rewritten")
    assert problems([], [a | {"status": "done"}])[0].startswith("D001: done, but")
    assert problems([], [a | {"status": "dropped", "note": "안 씀"}])[0].startswith("D001: dropped without")
    assert problems([a], [a | {"status": "dropped", "note": "사용자 11-30: 안 씀"}]) == []
    assert problems([], [a, a]) == ["an id appears twice"]
    assert problems([], [a | {"status": "proposal"}])[0].startswith("D001: proposal without")
    assert problems([a], [a | {"status": "proposal", "note": "초안의 제안"}]) == []


def test_the_review_packet_holds_the_list_and_never_question_sets(tmp_path, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("review_packet", ROOT / "scripts" / "review_packet.py")
    rp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rp)
    out = {"rev-parse": "f" * 40 + "\n", "--name-only": "app/window.py\ncontent/bench/new/q.json\n"}
    calls = []

    def git(*args):
        calls.append(args)
        return next((v for k, v in out.items() if k in args), "+ diff body")
    monkeypatch.setattr(rp, "git", git)
    text = rp.packet("origin/main")
    assert "D001" in text and "independent-review: approve " + "f" * 40 in text
    import re
    assert not re.search(r"^independent-review:", text, re.M)  # a packet pasted into a comment casts no verdict
    assert "## UI 파일이 바뀜" in text and "- content/bench/new/q.json" in text
    out["--name-only"] = "scripts/x.py\n"
    assert "## UI 파일이 바뀜" not in rp.packet("origin/main")  # the section comes from the UI file, not the fixed ask
    shown = [a for a in calls if "--" in a][0]
    assert "content/bench/new/q.json" not in shown  # a question set's contents never reach the reviewer
