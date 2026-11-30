"""The checks only count while CI really runs them. Removing one of these lines made no test fail (2026-11-28,
found by breaking each guard on purpose), so the lines themselves are pinned here."""

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
FLOWS = ROOT / ".github" / "workflows"


def runs_of(flow: str, job: str) -> list[str]:
    jobs = yaml.safe_load((FLOWS / flow).read_text(encoding="utf-8"))["jobs"]
    return [step.get("run", "") for step in jobs[job]["steps"]]


def test_linux_and_windows_run_the_linter_and_all_tests():
    for job in ("test", "windows"):
        assert "uv run ruff check ." in runs_of("ci.yml", job) and "uv run pytest -q" in runs_of("ci.yml", job), job


def test_the_blender_job_runs_tests_in_a_real_blender():
    assert any(r.startswith("uv run pytest") and "-m blender" in r for r in runs_of("ci.yml", "blender"))


def test_main_checks_itself_after_every_merge():
    ci = yaml.safe_load((FLOWS / "ci.yml").read_text(encoding="utf-8"))
    assert "python3 scripts/merge_pr.py --verify" in runs_of("ci.yml", "merged")
    assert {"push", "workflow_dispatch", "pull_request"} <= set(ci[True])  # YAML reads the key 'on' as true
    assert ci[True]["push"]["branches"] == ["main"]


def test_the_hold_label_fails_its_check():
    step = yaml.safe_load((FLOWS / "hold.yml").read_text(encoding="utf-8"))["jobs"]["hold"]["steps"][0]
    assert step["if"] == "contains(github.event.pull_request.labels.*.name, 'hold')" and "exit 1" in step["run"]


def test_the_review_job_asks_for_the_retro():
    runs = runs_of("hold.yml", "review")
    assert any("scripts/retro_due.py --ci" in r for r in runs)


def test_a_repository_session_starts_with_the_goal_gap_and_the_notes():
    hooks = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))["hooks"]["SessionStart"]
    commands = " ".join(h["command"] for group in hooks for h in group["hooks"])
    assert "scripts/goal_gap.py\" --share" in commands and "scripts/session_notes.py" in commands


def test_the_costly_jobs_wait_for_the_merge_label():
    """11-29: free Actions minutes ran low (Windows counts double). windows and blender run once 'merge' is on the PR,
    and still have to pass there (scripts/merge_pr.py REQUIRED), so skipping them earlier lets nothing through."""
    ci = yaml.safe_load((FLOWS / "ci.yml").read_text(encoding="utf-8"))
    assert "labeled" in ci[True]["pull_request"]["types"]
    for job in ("windows", "blender"):
        gate = ci["jobs"][job]["if"]
        assert "contains(github.event.pull_request.labels.*.name, 'merge')" in gate and "inputs.full" in gate, job
    assert "github.event.label.name == 'merge'" in ci["concurrency"]["cancel-in-progress"]
