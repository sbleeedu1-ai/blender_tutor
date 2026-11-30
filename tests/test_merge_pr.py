"""A pull request is merged only when every required check passed on its head (scripts/merge_pr.py).
GitHub's branch protection is not enforced on this private repository, so this script and CI hold the rule."""

import importlib.util
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("merge_pr", ROOT / "scripts" / "merge_pr.py")
merge_pr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(merge_pr)

OPEN = {"state": "OPEN", "isDraft": False, "labels": ["merge"]}


def runs(**conclusions):
    green = {name: "success" for name in merge_pr.REQUIRED} | conclusions
    return [{"id": i, "name": name, "status": "completed" if c else "in_progress", "conclusion": c}
            for i, (name, c) in enumerate(green.items(), 1)]


def test_all_required_checks_green_may_merge():
    assert merge_pr.verdict(OPEN, runs()) == []


def test_a_failed_running_or_missing_check_refuses():
    assert merge_pr.verdict(OPEN, runs(windows="failure")) == ["check 'windows' ended as failure"]
    assert merge_pr.verdict(OPEN, runs(blender=None)) == ["check 'blender' is still running"]
    assert merge_pr.verdict(OPEN, runs(test="cancelled", blender="skipped")) == [
        "check 'test' ended as cancelled", "check 'blender' ended as skipped"]
    assert merge_pr.verdict(OPEN, [r for r in runs() if r["name"] != "test"]) == ["check 'test' has not run on this head"]
    assert len(merge_pr.verdict(OPEN, [])) == len(merge_pr.REQUIRED)


def test_the_newest_run_of_a_check_decides():
    rerun_failed = runs() + [{"id": 99, "name": "test", "status": "completed", "conclusion": "failure"}]
    assert merge_pr.verdict(OPEN, rerun_failed) == ["check 'test' ended as failure"]
    waiting = runs() + [{"id": 99, "name": "hold", "status": "queued", "conclusion": None, "started_at": None}]
    assert merge_pr.verdict(OPEN, waiting) == ["check 'hold' is still running"]
    fixed = [{"id": 0, "name": "test", "status": "completed", "conclusion": "failure"}] + runs()
    assert merge_pr.verdict(OPEN, fixed) == []


def test_a_skipped_run_does_not_hide_an_earlier_one():
    """A label other than 'merge' re-runs ci with every job skipped (11-29); only skipped runs still refuse."""
    later = {"id": 99, "name": "windows", "status": "completed", "conclusion": "skipped"}
    assert merge_pr.verdict(OPEN, runs() + [later]) == []
    only = [r for r in runs() if r["name"] != "windows"] + [later]
    assert merge_pr.verdict(OPEN, only) == ["check 'windows' ended as skipped"]


def test_hold_label_draft_and_closed_refuse_even_when_green():
    assert merge_pr.verdict({**OPEN, "labels": ["merge", "hold"]}, runs()) != []
    assert merge_pr.verdict({**OPEN, "isDraft": True}, runs()) == ["the PR is a draft"]
    assert merge_pr.verdict({**OPEN, "state": "CLOSED"}, runs()) == ["the PR is closed, not open"]


def test_a_conflict_with_main_is_named_as_the_cause():
    """2026-11-28 retro: two PRs sat unmerged after another merge; with a conflict GitHub starts no checks at all."""
    why = merge_pr.verdict({**OPEN, "mergeable": "CONFLICTING"}, [])
    assert why[0] == "the PR conflicts with main: merge main into its branch and push"
    assert merge_pr.verdict({**OPEN, "mergeable": "MERGEABLE"}, runs()) == []


def test_required_checks_are_the_jobs_ci_runs_on_a_pull_request():
    """A job added to CI must be added to REQUIRED too, or a PR could merge while the new job is red."""
    flows = ROOT / ".github" / "workflows"
    ci = yaml.safe_load((flows / "ci.yml").read_text(encoding="utf-8"))["jobs"]
    hold = yaml.safe_load((flows / "hold.yml").read_text(encoding="utf-8"))["jobs"]
    on_pr = {name for name, job in ci.items() if "!= 'pull_request'" not in str(job.get("if", ""))}  # 'merged' runs on main only
    assert set(merge_pr.REQUIRED) == on_pr | set(hold), "scripts/merge_pr.py REQUIRED and the CI jobs differ"


def test_only_the_merge_workflow_and_the_script_merge():
    """The merge workflow runs main's copy of the script (workflow_run), so a PR cannot change what judges it."""
    flow = yaml.safe_load((ROOT / ".github" / "workflows" / "merge.yml").read_text(encoding="utf-8"))
    assert set(flow[True]) == {"workflow_run"}  # YAML reads the key 'on' as true
    steps = [s.get("run", "") for job in flow["jobs"].values() for s in job["steps"]]
    assert any("scripts/merge_pr.py --labeled" in s for s in steps)
    for name in ("ci.yml", "hold.yml"):
        assert "pr merge" not in (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")


def test_merge_calls_github_only_when_nothing_speaks_against_it(monkeypatch):
    called = []
    monkeypatch.setattr(merge_pr, "gh", lambda *a, **k: called.append(a) or "")
    monkeypatch.setattr(merge_pr, "pull", lambda n: {**OPEN, "headRefOid": "abc1234def"})
    monkeypatch.setattr(merge_pr, "check_runs", lambda sha: runs(test="failure"))
    assert merge_pr.merge(7) == ["check 'test' ended as failure"] and called == []
    monkeypatch.setattr(merge_pr, "check_runs", lambda sha: runs())
    assert merge_pr.merge(7) == []
    assert called == [("pr", "merge", "7", "--merge", "--match-head-commit", "abc1234def")]  # the head that was judged


def test_main_asks_how_its_top_commit_got_there(monkeypatch):
    sha = "f" * 40
    pr = {"number": 9, "merged_at": "2026-11-28T00:00:00Z", "merge_commit_sha": sha, "labels": [], "head": {"sha": "h"}}
    monkeypatch.setattr(merge_pr, "gh", lambda *a, **k: "[]")
    assert "without a merged pull request" in merge_pr.verify(sha)[0]  # a direct push
    commit = {"sha": sha, "parents": [{"sha": "e" * 40}]}
    monkeypatch.setattr(merge_pr, "gh", lambda *a, **k: json.dumps(commit if a[1].endswith(sha) else []))
    assert "without a merged pull request" in merge_pr.verify(sha)[0]  # a direct push on top of history
    monkeypatch.setattr(merge_pr, "gh", lambda *a, **k: json.dumps({**commit, "parents": []} if a[1].endswith(sha) else []))
    assert merge_pr.verify(sha) == []  # the public repository's first commit (2026-11-30) had no PR to come from
    monkeypatch.setattr(merge_pr, "gh", lambda *a, **k: json.dumps([pr]))
    monkeypatch.setattr(merge_pr, "check_runs", lambda s: runs(blender="failure"))
    assert merge_pr.verify(sha) == ["PR #9 was merged although check 'blender' ended as failure"]
    monkeypatch.setattr(merge_pr, "check_runs", lambda s: runs())
    assert merge_pr.verify(sha) == []
    monkeypatch.setattr(merge_pr, "gh", lambda *a, **k: json.dumps([{**pr, "merge_commit_sha": "0" * 40}]))
    assert merge_pr.verify(sha) != []  # a PR that only contains the commit does not vouch for it


def test_a_merge_whose_check_on_main_did_not_start_is_not_a_success(monkeypatch):
    """11-28 outside review: the run printed 'could not start ci on main' and still ended green."""
    class Done:
        returncode, stderr = 1, "HTTP 403"
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setattr(merge_pr, "gh", lambda *a, **k: json.dumps([{"number": 3}]))
    monkeypatch.setattr(merge_pr, "merge", lambda n: [])
    monkeypatch.setattr(merge_pr.subprocess, "run", lambda *a, **k: Done)
    assert merge_pr.merge_labeled() == 1
    Done.returncode = 0
    assert merge_pr.merge_labeled() == 0
