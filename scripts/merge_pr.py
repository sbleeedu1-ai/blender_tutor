#!/usr/bin/env python3
"""The one way a pull request gets into main: merged only when every required check passed on its current head.

GitHub's own branch protection is not enforced on a private repository of a free account (2026-11-28), so the
rule "a PR whose CI failed is not merged" (AGENTS.md) lives here instead.

    python3 scripts/merge_pr.py 43         # merge PR 43 if it is ready, else say why not and exit 1
    python3 scripts/merge_pr.py --labeled  # what .github/workflows/merge.yml runs: every open PR labeled 'merge'
    python3 scripts/merge_pr.py --verify   # what CI runs on main: was HEAD merged from a PR whose checks passed?

Sessions without a signed-in gh (the cloud threads) do not run this file: they put the label 'merge' on the PR
and the merge workflow runs it. Needs gh, signed in (GH_TOKEN in CI). No other dependencies.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

REQUIRED = ("hold", "review", "test", "windows", "blender")  # job names in .github/workflows/{hold,ci}.yml (tests/test_merge_pr.py)
MERGE_LABEL, HOLD_LABEL = "merge", "hold"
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


def verdict(pr: dict, runs: list[dict]) -> list[str]:
    """Why this PR may not be merged; empty when it may. pr: state, isDraft, labels (names); runs: check runs of its head."""
    why = []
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


def pull(number: int) -> dict:
    pr = json.loads(gh("pr", "view", str(number), "--json", "number,state,isDraft,labels,headRefOid,baseRefName,mergeable"))
    return {**pr, "labels": [label["name"] for label in pr["labels"]]}


def merge(number: int) -> list[str]:
    """Merges the PR when it is ready and returns []; else returns the reasons and merges nothing."""
    pr = pull(number)
    why = verdict(pr, check_runs(pr["headRefOid"]))
    if not why:  # --match-head-commit: a push that lands between the look and the merge stops the merge
        gh("pr", "merge", str(number), "--merge", "--match-head-commit", pr["headRefOid"], hint=REFUSED)
        print(f"PR #{number}: merged at {pr['headRefOid'][:7]} ({', '.join(REQUIRED)} all passed)")
    return why


def merge_labeled() -> int:
    """Every open PR that carries 'merge'. One that is not ready yet is left alone: the next finished CI run tries again."""
    numbers = [pr["number"] for pr in json.loads(gh("pr", "list", "--state", "open", "--label", MERGE_LABEL, "--json", "number"))]
    merged = 0
    for number in numbers:
        why = merge(number)
        merged += not why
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
    why = verdict({"labels": [label["name"] for label in pr["labels"]]}, check_runs(pr["head"]["sha"]))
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
