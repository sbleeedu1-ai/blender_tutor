#!/usr/bin/env python3
"""Counts the merges into main since the last retro, so a retro is started by a number and not by memory.

A retro reads the last merges (failed CI runs, fix-up commits, reverts, conflicts) and turns a mistake seen twice
into a test or a CI check (AGENTS.md "되돌아보기"). Its record is a file in retros/. The idea sat in a note as
"later" from 2026-11-26; nothing counted, so it never ran.

    python3 scripts/retro_due.py           # how many merges since the last retro, and whether one is due
    python3 scripts/retro_due.py --ci      # the 'review' job (.github/workflows/hold.yml): a warning on the PR
    python3 scripts/retro_due.py --share   # also write the count where the hourly check reads it (ops/retro.json)

Only a PR that adds a new record starts the count again; fixing a word in an old record does not. A late retro
never stops a PR: both outside reviews (2026-11-28) said a block days before the talk would hold up urgent fixes
or get a hollow record written to pass. The hourly check asks for the retro and, when it stays undone, tells the
user. Standard library only.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FOLDER = "retros"
EVERY = 10  # merges into main between retros: from here on the hourly check asks for one
LATE = 5  # merges past EVERY with no retro: the hourly check tells the user
SHARED = Path("/mnt/project-files/v2/ops/retro.json")
RANGE = re.compile(r"^범위\s*[:：]\s*\S", re.M)
OUTCOME = re.compile(r"검사\s*[:：]|코드로 못 옮김\s*[:：]|되풀이된 실수 없음")
CHECK_PATH = re.compile(r"검사\s*[:：]\s*`([^`]+)`")


def _git(*args: str, cwd: Path = ROOT) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    if done.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout.strip()


def since_retro(ref: str = "HEAD", cwd: Path = ROOT) -> tuple[int, str]:
    """(commits on ref's first-parent line after the last one that added a record to retros/, that commit as
    'sha date'). On main every first-parent commit is one merged PR. With no retro yet, every commit counts."""
    last = _git("log", "--first-parent", "-1", "--diff-filter=A", "--format=%h %cs", ref, "--", FOLDER, cwd=cwd)
    if not last:
        return int(_git("rev-list", "--first-parent", "--count", ref, cwd=cwd)), "없음"
    return int(_git("rev-list", "--first-parent", "--count", f"{last.split()[0]}..{ref}", cwd=cwd)), last


def state(n: int) -> str:
    """'ok', 'due' (start a retro) or 'late' (tell the user). n counts merges already on main."""
    return "late" if n >= EVERY + LATE else "due" if n >= EVERY else "ok"


def shape(text: str, root: Path = ROOT) -> list[str]:
    """What a retro record lacks: the merges it covers, an outcome for what it found, and check files that exist."""
    why = []
    if not RANGE.search(text):
        why.append("no '범위:' line (which merges it read)")
    if not OUTCOME.search(text):
        why.append("no outcome: each repeated mistake needs '검사: `path`' or '코드로 못 옮김: 이유', "
                   "or the record says '되풀이된 실수 없음'")
    why += [f"'검사: `{p}`' names a file that does not exist" for p in CHECK_PATH.findall(text)
            if not (root / p.split("::")[0]).exists()]
    return why


def main(argv: list[str]) -> int:
    ci = "--ci" in argv
    # a PR's merge commit (CI) is itself the next merge; elsewhere count what main already has
    ref = "HEAD"
    if not ci:
        try:
            ref = _git("rev-parse", "--verify", "-q", "origin/main") and "origin/main"
        except RuntimeError:
            pass  # no remote here: count this checkout
    n, last = since_retro(ref)
    on_main = n - 1 if ci and n else n
    how = (f"되돌아보기: 그동안 병합된 PR의 실패한 CI·고쳐 올린 커밋·충돌을 읽고, 두 번 나온 실수는 시험이나 CI 검사로 "
           f"만들고, {FOLDER}/<날짜>.md에 적어 PR로 낸다(AGENTS.md '되돌아보기').")
    line = f"RETRO: {state(on_main)} · 마지막 되돌아보기({last}) 뒤 main 병합 {on_main}번 · {EVERY}번마다"
    if "--share" in argv and SHARED.parent.is_dir():
        SHARED.write_text(json.dumps({"since": on_main, "last": last, "every": EVERY, "late": EVERY + LATE,
                                      "main": _git("rev-parse", "--short", ref),
                                      "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
                                     ensure_ascii=False) + "\n", encoding="utf-8")
    due = state(on_main) != "ok"
    if ci and due:  # shown on the PR page; a late retro is asked for, it never stops a PR
        print(f"::warning title=되돌아보기 할 때::main 병합 {on_main}번째. {how}")
    print(line + (f"\n{how}" if due else ""))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except RuntimeError as e:  # e.g. a shallow checkout: say so instead of counting wrong
        print(f"RETRO: 모름 · {e}")
        sys.exit(0)
