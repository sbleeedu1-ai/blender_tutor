"""A retro is due by count: merges into main since the last file added to retros/ (scripts/retro_due.py)."""

import importlib.util
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("retro_due", ROOT / "scripts" / "retro_due.py")
retro_due = importlib.util.module_from_spec(spec)
spec.loader.exec_module(retro_due)


def git(repo, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *args],
                   cwd=repo, check=True, capture_output=True)


def merge_a_pr(repo, name, path=None):
    """One PR with two commits, merged with a merge commit: it counts as one."""
    git(repo, "checkout", "-q", "-b", name)
    for i in range(2):
        target = repo / (path or f"{name}.txt")
        target.parent.mkdir(exist_ok=True)
        target.write_text(f"{name} {i}\n", encoding="utf-8")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", f"{name} {i}")
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--no-ff", "-m", f"Merge {name}", name)


def test_counts_merged_prs_since_the_last_retro(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "a.txt").write_text("a\n", encoding="utf-8")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "first")
    merge_a_pr(tmp_path, "one")
    assert retro_due.since_retro("main", tmp_path) == (2, "없음")  # no retro yet: everything counts
    merge_a_pr(tmp_path, "retro", "retros/2026-11-28.md")
    assert retro_due.since_retro("main", tmp_path)[0] == 0  # the retro's own merge starts the count again
    merge_a_pr(tmp_path, "two")
    merge_a_pr(tmp_path, "three")
    n, last = retro_due.since_retro("main", tmp_path)
    assert n == 2 and last.split()[1][:2] == "20"  # two PRs of two commits each = two merges; 'sha date'
    merge_a_pr(tmp_path, "typo", "retros/2026-11-28.md")  # a word fixed in the old record is not a new retro
    assert retro_due.since_retro("main", tmp_path)[0] == 3


def test_due_at_every_and_late_after_that():
    every, late = retro_due.EVERY, retro_due.LATE
    assert retro_due.state(every - 1) == "ok"
    assert retro_due.state(every) == "due" and retro_due.state(every + late - 1) == "due"
    assert retro_due.state(every + late) == "late"


def test_a_late_retro_warns_on_the_pr_and_never_stops_it(monkeypatch, capsys):
    """Both outside reviews (11-28): a block would hold up urgent fixes or get a hollow record written to pass."""
    monkeypatch.setattr(retro_due, "since_retro", lambda ref="HEAD", cwd=None: (99, "abc1234 2026-11-28"))
    assert retro_due.main(["--ci"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("::warning") and "RETRO: late" in out and "병합 98번" in out


def test_a_record_needs_its_range_an_outcome_and_real_check_files(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_x.py").write_text("", encoding="utf-8")
    good = "범위: #41-#50\n| 충돌 | #46, #47 | 검사: `tests/test_x.py::test_a` |\n| 말투 | #44 | 코드로 못 옮김: 판단의 문제 |\n"
    assert retro_due.shape(good, tmp_path) == []
    assert retro_due.shape("범위: #41-#50\n되풀이된 실수 없음. 본 것: 실패한 CI 0개\n", tmp_path) == []
    assert "범위" in retro_due.shape("| 충돌 | 검사: `tests/test_x.py` |", tmp_path)[0]
    assert "outcome" in retro_due.shape("범위: #41-#50\n잘했다\n", tmp_path)[0]
    assert "does not exist" in retro_due.shape("범위: #1-#2\n검사: `tests/test_gone.py`\n", tmp_path)[0]


def test_every_record_in_the_repository_is_well_formed():
    records = sorted((ROOT / retro_due.FOLDER).glob("*.md"))
    assert records, "retros/ holds no record: the count would start from the first commit"
    for record in records:
        assert retro_due.shape(record.read_text(encoding="utf-8")) == [], record.name


def test_the_review_job_runs_the_count_on_full_history():
    """A shallow checkout cannot count: the job that runs --ci must fetch all of main's history."""
    import yaml
    job = yaml.safe_load((ROOT / ".github" / "workflows" / "hold.yml").read_text(encoding="utf-8"))["jobs"]["review"]
    steps = job["steps"]
    assert any("scripts/retro_due.py --ci" in s.get("run", "") for s in steps)
    assert any(s.get("with", {}).get("fetch-depth") == 0 for s in steps)
