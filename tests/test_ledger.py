"""bench/ledger.jsonl keeps every bench run: lines are only ever added at the end."""

import json
import subprocess

from bench.ledger import LEDGER, ROOT


def test_ledger_lines_are_json_rows():
    if LEDGER.exists():
        for line in LEDGER.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            assert {"ts", "commit", "label", "cases", "solved"} <= row.keys()


def test_ledger_is_append_only():
    """Against the last commit (local edits) and its parent (what a PR or push changed)."""
    rel = LEDGER.relative_to(ROOT).as_posix()
    parent = subprocess.run(["git", "rev-parse", "--verify", "-q", "HEAD^1"], cwd=ROOT, capture_output=True, text=True)
    from tests.test_pr_split import is_root_commit
    if parent.returncode != 0 and is_root_commit():  # the public repository's first commit (2026-11-30)
        return
    assert parent.returncode == 0, "no parent commit to compare with (CI needs checkout fetch-depth: 2)"
    now = LEDGER.read_text(encoding="utf-8") if LEDGER.exists() else ""
    for ref in ("HEAD", "HEAD^1"):
        before = subprocess.run(["git", "show", f"{ref}:{rel}"], cwd=ROOT, capture_output=True, text=True,
                                encoding="utf-8")  # the ledger holds Korean labels; Windows would guess cp1252
        if before.returncode == 0:  # else the ledger did not exist yet there
            assert now.startswith(before.stdout), (
                f"{rel} lost or changed lines recorded at {ref}. Every run stays recorded; add lines at the end only.")


def test_report_says_where_answers_came_from_and_marks_a_single_run(monkeypatch):
    from bench import ledger
    def r(label, proxy=False, answers=None, freeze="a"):
        return {"label": label, "cases": 50, "solved": 20, "bench_frozen": True, "dirty": False, "freeze": freeze,
                "strict": {"맞음": 10}, "args": {"set": "check", "proxy": proxy, "answers": answers, "offline": ["replay", "x"]}}
    monkeypatch.setattr(ledger, "rows", lambda: [r("real"), r("stand", proxy=True), r("given", answers="f.jsonl"),
                                                 r("two"), r("two", freeze="b")])
    by = {line.split(" ")[0]: line for line in ledger.report()}
    assert "실측" in by["real"] and "(1판)" in by["real"]
    assert "대리" in by["stand"] and "주어진 답" in by["given"]
    assert "(1판)" not in by["two"] and "2 bench freezes mixed" in by["two"]


def test_ledger_rows_alone_do_not_mark_a_run_dirty(tmp_path, monkeypatch):
    import bench.ledger as ledger

    def git(*a):
        subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q")
    (tmp_path / "bench").mkdir()
    (tmp_path / "bench" / "ledger.jsonl").write_text("{}\n")
    (tmp_path / "code.py").write_text("x = 1\n")
    git("add", ".")
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init")
    monkeypatch.setattr(ledger, "ROOT", tmp_path)
    (tmp_path / "bench" / "ledger.jsonl").write_text("{}\n{}\n")
    assert not ledger.dirty()
    (tmp_path / "code.py").write_text("x = 2\n")
    assert ledger.dirty()
