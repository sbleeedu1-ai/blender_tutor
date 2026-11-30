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

HEAD = "abc1234def"
OPEN = {"state": "OPEN", "isDraft": False, "labels": ["merge"], "headRefOid": HEAD}
APPROVED = [("approve", "abc1234")]


def v(pr, rs, revs=APPROVED, failed=0):
    return merge_pr.verdict(pr, rs, revs, failed)


def runs(**conclusions):
    green = {name: "success" for name in merge_pr.REQUIRED} | conclusions
    return [{"id": i, "name": name, "status": "completed" if c else "in_progress", "conclusion": c}
            for i, (name, c) in enumerate(green.items(), 1)]


def test_all_required_checks_green_may_merge():
    assert v(OPEN, runs()) == []


def test_a_failed_running_or_missing_check_refuses():
    assert v(OPEN, runs(windows="failure")) == ["check 'windows' ended as failure"]
    assert v(OPEN, runs(blender=None)) == ["check 'blender' is still running"]
    assert v(OPEN, runs(test="cancelled", blender="skipped")) == [
        "check 'test' ended as cancelled", "check 'blender' ended as skipped"]
    assert v(OPEN, [r for r in runs() if r["name"] != "test"]) == ["check 'test' has not run on this head"]
    assert len(v(OPEN, [])) == len(merge_pr.REQUIRED)


def test_the_newest_run_of_a_check_decides():
    rerun_failed = runs() + [{"id": 99, "name": "test", "status": "completed", "conclusion": "failure"}]
    assert v(OPEN, rerun_failed) == ["check 'test' ended as failure"]
    waiting = runs() + [{"id": 99, "name": "hold", "status": "queued", "conclusion": None, "started_at": None}]
    assert v(OPEN, waiting) == ["check 'hold' is still running"]
    fixed = [{"id": 0, "name": "test", "status": "completed", "conclusion": "failure"}] + runs()
    assert v(OPEN, fixed) == []


def test_a_skipped_run_does_not_hide_an_earlier_one():
    """A label other than 'merge' re-runs ci with every job skipped (11-29); only skipped runs still refuse."""
    later = {"id": 99, "name": "windows", "status": "completed", "conclusion": "skipped"}
    assert v(OPEN, runs() + [later]) == []
    only = [r for r in runs() if r["name"] != "windows"] + [later]
    assert v(OPEN, only) == ["check 'windows' ended as skipped"]


def test_hold_label_draft_and_closed_refuse_even_when_green():
    assert v({**OPEN, "labels": ["merge", "hold"]}, runs()) != []
    assert v({**OPEN, "isDraft": True}, runs()) == ["the PR is a draft"]
    assert v({**OPEN, "state": "CLOSED"}, runs()) == ["the PR is closed, not open"]


def test_a_conflict_with_main_is_named_as_the_cause():
    """2026-11-28 retro: two PRs sat unmerged after another merge; with a conflict GitHub starts no checks at all."""
    why = v({**OPEN, "mergeable": "CONFLICTING"}, [])
    assert why[0] == "the PR conflicts with main: merge main into its branch and push"
    assert v({**OPEN, "mergeable": "MERGEABLE"}, runs()) == []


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
    assert set(flow[True]) == {"workflow_run", "issue_comment"}  # YAML reads the key 'on' as true; comment = a review verdict
    steps = [s.get("run", "") for job in flow["jobs"].values() for s in job["steps"]]
    assert any("scripts/merge_pr.py --labeled" in s for s in steps)
    for name in ("ci.yml", "hold.yml"):
        assert "pr merge" not in (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")


def test_merge_calls_github_only_when_nothing_speaks_against_it(monkeypatch):
    called = []
    monkeypatch.setattr(merge_pr, "gh", lambda *a, **k: called.append(a) or "")
    monkeypatch.setattr(merge_pr, "pull", lambda n: OPEN)
    monkeypatch.setattr(merge_pr, "comments", lambda n: [c("independent-review: approve abc1234", "1")])
    monkeypatch.setattr(merge_pr, "check_runs", lambda sha: runs(test="failure"))
    assert merge_pr.merge(7) == ["check 'test' ended as failure"] and called == []
    monkeypatch.setattr(merge_pr, "check_runs", lambda sha: runs())
    assert merge_pr.merge(7) == []
    assert called == [("pr", "merge", "7", "--merge", "--match-head-commit", "abc1234def")]  # the head that was judged


def test_main_asks_how_its_top_commit_got_there(monkeypatch):
    sha = "f" * 40
    pr = {"number": 9, "merged_at": "2026-11-28T00:00:00Z", "merge_commit_sha": sha, "labels": [], "head": {"sha": "abc1234"}}
    monkeypatch.setattr(merge_pr, "comments", lambda n: [c("independent-review: approve abc1234", "1")])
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


def c(body, at, who="OWNER"):
    return {"body": body, "created_at": at, "author_association": who}


def test_a_merge_needs_a_separate_review_that_approved_this_head():
    """11-30 user: a reviewer with no earlier context reads the diff and decisions.json before a merge."""
    assert len(v(OPEN, runs(), revs=[])) == 1 and "no independent review" in v(OPEN, runs(), revs=[])[0]
    assert "no independent review" in v(OPEN, runs(), revs=[("approve", "0ld0ld0")])[0]  # an approval of an older push
    assert "asked for changes" in v(OPEN, runs(), revs=[("approve", "abc1234"), ("changes", "abc1234")])[0]
    assert v(OPEN, runs(), revs=[("changes", "0ld0ld0"), ("approve", "abc1234")]) == []


def test_review_lines_are_read_from_comments_and_a_reset_starts_the_count_again():
    got = merge_pr.reviews([c("x\nindependent-review: changes 1111111 (2 findings)", "2"),
                            c("independent-review: approve 2222222", "3"),
                            c("independent-review:approve", "4"),  # no sha: not a verdict
                            c("independent-review: changes 0000000", "1")])
    assert got == [("changes", "0000000"), ("changes", "1111111"), ("approve", "2222222")]
    assert merge_pr.reviews([c("independent-review: changes 1111111", "1"), c("attempts: reset", "2"),
                             c("independent-review: approve 2222222", "3")]) == [("approve", "2222222")]
    # a stranger's comment (the repo will be public) neither approves nor resets
    assert merge_pr.reviews([c("independent-review: changes 1111111", "1"), c("attempts: reset", "2", who="NONE"),
                             c("independent-review: approve 2222222", "3", who="CONTRIBUTOR")]) == [("changes", "1111111")]


def test_three_failed_tries_stop_the_pr_until_the_user_says_go_on():
    """11-30 user: cap every loop at 3 tries before a human. A try = a reviewed head; it fails on 'changes' or a
    failed required check. The user's hold and a run cancelled by a newer push are not failed tries."""
    runs_of = {"a": runs(test="failure"), "b": runs(), "c": runs(hold="failure"), "d": runs(windows="cancelled")}.get
    assert merge_pr.failed_tries([("approve", "a"), ("changes", "b"), ("approve", "b"), ("approve", "c"),
                                  ("approve", "d")], runs_of) == 2
    assert merge_pr.failed_tries([("approve", "a"), ("approve", "a")], runs_of) == 1  # one head, one try
    assert merge_pr.failed_tries([("changes", "b"), ("changes", "b"), ("approve", "a")], runs_of) == 2
    assert "3 tries failed" in v(OPEN, runs(), failed=3)[0]
    assert v(OPEN, runs(), failed=2) == []


def test_a_capped_pr_makes_the_merge_run_fail_so_its_thread_hears_it(monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(merge_pr, "gh", lambda *a, **k: json.dumps([{"number": 3}]))
    monkeypatch.setattr(merge_pr, "merge", lambda n: ["3 tries failed (limit 3): stop and ask the user"])
    assert merge_pr.merge_labeled() == 1
    monkeypatch.setattr(merge_pr, "merge", lambda n: ["no independent review of this head"])
    assert merge_pr.merge_labeled() == 0  # not ready yet is not a failure: the next run tries again


def test_a_sha_github_cannot_find_does_not_stop_the_run(monkeypatch):
    def gh(*a, **k):
        raise SystemExit("gh api failed: No commit found for SHA: 0ld0ld0")
    monkeypatch.setattr(merge_pr, "gh", gh)
    assert merge_pr.runs_or_none("0ld0ld0") == []
