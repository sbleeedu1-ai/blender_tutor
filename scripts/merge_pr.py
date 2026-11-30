#!/usr/bin/env python3
"""The one way a pull request gets into main: merged only when every required check passed on its current head.

GitHub's own branch protection is not enforced on a private repository of a free account (2026-11-28), so the
rule "a PR whose CI failed is not merged" (AGENTS.md) lives here instead.

    python3 scripts/merge_pr.py 43         # merge PR 43 if it is ready, else say why not and exit 1
    python3 scripts/merge_pr.py --labeled  # what .github/workflows/merge.yml runs: every open PR labeled 'merge'
    python3 scripts/merge_pr.py --verify   # what CI runs on main: was HEAD merged from a PR whose checks passed?

Besides the checks it needs a separate review that approved the head (scripts/review_packet.py), and it stops a PR
after 3 failed tries until the user says go on.

Sessions without a signed-in gh (the cloud threads) do not run this file: they put the label 'merge' on the PR
and the merge workflow runs it. Needs gh, signed in (GH_TOKEN in CI). No other dependencies.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys

REQUIRED = ("hold", "review", "test", "windows", "blender")  # job names in .github/workflows/{hold,ci}.yml (tests/test_merge_pr.py)
MERGE_LABEL, HOLD_LABEL = "merge", "hold"
# Separate review (AGENTS.md, 11-30 user): a reviewer with no earlier context reads scripts/review_packet.py's
# packet (the diff + decisions.json) and the PR gets a comment line "independent-review: approve <head sha>" or
# "independent-review: changes <sha>". A push after an approval needs a new one: the approval names the head.
REVIEW = re.compile(r"^independent-review:\s*(approve|changes)\s+([0-9a-f]{7,40})\b", re.M)
RESET = re.compile(r"^attempts:\s*reset\b", re.M)  # written only on the user's word: the count starts again
MAX_FAILED = 3  # failed tries per PR, then stop and ask the user (AGENTS.md; tests/test_merge_pr.py)
TRUSTED = ("OWNER", "MEMBER", "COLLABORATOR")  # a verdict or reset from anyone else is ignored (the repo will go public)
FAILED = ("failure", "timed_out")  # 'cancelled' is a newer push replacing a run, not a failed try
REFUSED = (f"The checks passed ({', '.join(REQUIRED)}), but GitHub refused the merge itself. Read the error above: "
           "a conflict needs main merged into the branch; if the token lacks a right, run this script where gh is "
           "signed in. Do not merge with the button or a merge tool instead: tell the user (AGENTS.md).")


def latest(runs: list[dict]) -> dict[str, dict]:
    """The newest check run per name: a re-run that failed, or is still waiting, outweighs an older success.
    Ids grow with time; a run that waits in the queue has no start time yet, so the id decides.
    A skipped run never hides an earlier one: a label other than 'merge' re-runs ci with every job skipped (11-29)."""
    out: dict[str, dict] = {}
    for run in sorted(runs, key=lambda r: r.get("id") or 0):
        if run.get("conclusion") != "skipped" or run["name"] not in out:
            out[run["name"]] = run
    return out


def reviews(comments: list[dict]) -> list[tuple[str, str]]:
    """(verdict, sha) of every review line since the last 'attempts: reset', oldest first."""
    out: list[tuple[str, str]] = []
    for c in sorted(comments, key=lambda c: c.get("created_at") or ""):
        if c.get("author_association") not in TRUSTED:
            continue
        body = c.get("body") or ""
        events = sorted([(m.start(), "reset", "") for m in RESET.finditer(body)] +
                        [(m.start(), m[1], m[2]) for m in REVIEW.finditer(body)])
        for _, kind, sha in events:
            out = [] if kind == "reset" else out + [(kind, sha)]
    return out


def failed_tries(revs: list[tuple[str, str]], runs_of) -> int:
    """A try is one reviewed head, counted once however many verdicts it got. It failed when a reviewer asked for
    changes on it, or it was approved and a required check (not the user's hold) failed on it. runs_of(sha) gives
    that head's check runs."""
    heads: dict[str, set[str]] = {}
    for kind, sha in revs:
        heads.setdefault(sha, set()).add(kind)
    failed = 0
    for sha, kinds in heads.items():
        newest = latest(runs_of(sha)) if "approve" in kinds else {}
        failed += "changes" in kinds or any(newest.get(n, {}).get("conclusion") in FAILED for n in REQUIRED if n != HOLD_LABEL)
    return failed


def verdict(pr: dict, runs: list[dict], revs: list[tuple[str, str]], failed: int) -> list[str]:
    """Why this PR may not be merged; empty when it may. pr: state, isDraft, labels (names), headRefOid; runs: check
    runs of its head; revs: reviews() of its comments; failed: failed_tries()."""
    why = []
    if failed >= MAX_FAILED:
        why.append(f"{failed} tries failed (limit {MAX_FAILED}): stop and ask the user. Go on only on the user's word, "
                   "with a PR comment line 'attempts: reset'")
    head = pr.get("headRefOid", "")
    mine = [kind for kind, sha in revs if head.startswith(sha)]
    if not mine:
        why.append("no independent review of this head: run python3 scripts/review_packet.py, give its packet to a "
                   "reviewer with no earlier context, and post its verdict line")
    elif mine[-1] != "approve":
        why.append("the independent review of this head asked for changes: fix only what it named, push, review again")
    if pr.get("state", "OPEN") != "OPEN":
        why.append(f"the PR is {pr['state'].lower()}, not open")
    if pr.get("isDraft"):
        why.append("the PR is a draft")
    if HOLD_LABEL in pr.get("labels", []):
        why.append("the PR carries the 'hold' label: the user put it on hold")
    if pr.get("mergeable") == "CONFLICTING":  # GitHub runs no checks on such a head, so say the cause, not "has not run"
        why.append("the PR conflicts with main: merge main into its branch and push")
    newest = latest(runs)
    for name in REQUIRED:
        run = newest.get(name)
        if run is None:
            why.append(f"check '{name}' has not run on this head")
        elif run.get("status") != "completed":
            why.append(f"check '{name}' is still running")
        elif run.get("conclusion") != "success":
            why.append(f"check '{name}' ended as {run.get('conclusion')}")
    return why


def gh(*args: str, hint: str = "") -> str:
    done = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8")
    if done.returncode != 0:
        raise SystemExit(f"gh {' '.join(args)} failed:\n{done.stderr.strip()}" + (f"\n{hint}" if hint else ""))
    return done.stdout


def check_runs(sha: str) -> list[dict]:
    pages = json.loads(gh("api", "--paginate", "--slurp", f"repos/{{owner}}/{{repo}}/commits/{sha}/check-runs?per_page=100"))
    return [run for page in pages for run in page["check_runs"]]


def comments(number: int) -> list[dict]:
    pages = json.loads(gh("api", "--paginate", "--slurp", f"repos/{{owner}}/{{repo}}/issues/{number}/comments?per_page=100"))
    return [c for page in pages for c in page]


def runs_or_none(sha: str) -> list[dict]:
    """check_runs for a sha written in a comment: one GitHub cannot find (a typo, a short sha) has no runs, so one
    bad comment does not stop the run for every labeled PR."""
    try:
        return check_runs(sha)
    except SystemExit as e:
        print(f"no check runs for {sha}: {e}")
        return []


def pull(number: int) -> dict:
    pr = json.loads(gh("pr", "view", str(number), "--json", "number,state,isDraft,labels,headRefOid,baseRefName,mergeable"))
    return {**pr, "labels": [label["name"] for label in pr["labels"]]}


def merge(number: int) -> list[str]:
    """Merges the PR when it is ready and returns []; else returns the reasons and merges nothing."""
    pr = pull(number)
    revs = reviews(comments(number))
    why = verdict(pr, check_runs(pr["headRefOid"]), revs, failed_tries(revs, runs_or_none))
    if not why:  # --match-head-commit: a push that lands between the look and the merge stops the merge
        gh("pr", "merge", str(number), "--merge", "--match-head-commit", pr["headRefOid"], hint=REFUSED)
        print(f"PR #{number}: merged at {pr['headRefOid'][:7]} ({', '.join(REQUIRED)} all passed)")
    return why


def merge_labeled() -> int:
    """Every open PR that carries 'merge'. One that is not ready yet is left alone: the next finished CI run tries again."""
    numbers = [pr["number"] for pr in json.loads(gh("pr", "list", "--state", "open", "--label", MERGE_LABEL, "--json", "number"))]
    merged = capped = 0
    for number in numbers:
        why = merge(number)
        merged += not why
        capped += any("tries failed" in w for w in why)
        if why:
            print(f"PR #{number}: not merged: " + "; ".join(why))
    if not numbers:
        print("no open PR carries the 'merge' label")
    if merged and os.environ.get("GITHUB_ACTIONS"):  # a merge by the workflow's own token starts no push run on main
        done = subprocess.run(["gh", "workflow", "run", "ci.yml", "--ref", "main"], capture_output=True, text=True)
        if done.returncode != 0:  # the merge is in, but nothing looks at main now: this run must not end green
            print(f"could not start ci on main: {done.stderr.strip()}\nStart it by hand (Actions > ci > Run workflow "
                  "on main): until it runs, main's own check ('merged') has not seen this merge.")
            return 1
        print("started ci on main")
    if capped:  # this run fails so the PR's thread hears it: a human decides now (AGENTS.md, 3 tries)
        print(f"{capped} PR(s) reached the limit of {MAX_FAILED} failed tries: ask the user")
        return 1
    return 0


def _root(sha: str) -> bool:
    """The commit has no parent on GitHub (asked there, so a shallow checkout cannot fake it)."""
    data = json.loads(gh("api", f"repos/{{owner}}/{{repo}}/commits/{sha}"))
    return isinstance(data, dict) and data.get("parents") == []


def verify(sha: str) -> list[str]:
    """Why the commit at the top of main should not be there; empty when it came from a PR whose checks all passed."""
    pulls = [p for p in json.loads(gh("api", f"repos/{{owner}}/{{repo}}/commits/{sha}/pulls"))
             if p.get("merged_at") and p.get("merge_commit_sha") == sha]
    if not pulls and _root(sha):
        return []  # the public repository's first commit (2026-11-30): the move itself, there was no PR to merge
    if not pulls:
        return [f"{sha[:7]} reached main without a merged pull request (a direct push skips every check)"]
    pr = pulls[0]
    revs = reviews(comments(pr["number"]))
    why = verdict({"labels": [label["name"] for label in pr["labels"]], "headRefOid": pr["head"]["sha"]},
                  check_runs(pr["head"]["sha"]), revs, 0)  # the try limit is for merging, not for judging main
    return [f"PR #{pr['number']} was merged although " + reason for reason in why]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("number", nargs="?", type=int, help="pull request to merge")
    ap.add_argument("--labeled", action="store_true", help="merge every open PR labeled 'merge' that is ready")
    ap.add_argument("--verify", nargs="?", const="HEAD", metavar="SHA", help="check how a commit on main got there")
    args = ap.parse_args()
    if args.labeled:
        return merge_labeled()
    if args.verify:
        sha = args.verify if args.verify != "HEAD" else subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        why = verify(sha)
        print("\n".join(why) if why else f"{sha[:7]}: merged from a pull request whose required checks all passed")
        if why:
            print("Merge only with scripts/merge_pr.py (or the 'merge' label). Fix main now: revert, or get the checks green.")
        return 1 if why else 0
    if args.number is None:
        ap.error("give a pull request number, --labeled or --verify")
    why = merge(args.number)
    if why:
        print(f"PR #{args.number}: not merged: " + "; ".join(why))
    return 1 if why else 0


if __name__ == "__main__":
    sys.exit(main())
