"""Runs at session start, after goal_gap: two small jobs that keep documents from going stale by hand.

1. Copies main's PLAN.md, BACKLOG.md, CHANGELOG.md and AGENTS.md to /mnt/project-files/v2/ (sessions without the
   repository read them there). Hand-kept copies drifted (2026-11-28: the copy still had a rule dropped from the
   repository), so the copy is made by code and carries the commit it came from. An older checkout never
   overwrites a newer copy.
2. Prints the rules in AGENTS.md whose end date has passed: a heading or line with "(만료 YYYY-MM-DD)".

Standard library only. Never fails the session: any error just prints a line.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHARED = Path("/mnt/project-files/v2")
DOCS = ("PLAN.md", "BACKLOG.md", "CHANGELOG.md", "AGENTS.md")
STAMP = re.compile(r"<!-- 자동 사본: 저장소 main (\w+) (\S+) ")
EXPIRES = re.compile(r"\(만료 (\d{4}-\d{2}-\d{2})\)")
KST = timezone(timedelta(hours=9))


def _git(*args: str) -> str | None:
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "TZ": "UTC"})  # format-local below then prints commit times in UTC
    return r.stdout if r.returncode == 0 else None


def expired(text: str, today: date) -> list[str]:
    return [line.strip().lstrip("#- ").strip() for line in text.splitlines()
            for m in [EXPIRES.search(line)] if m and date.fromisoformat(m.group(1)) <= today]


def newer(existing: str, when: str) -> bool:
    """True when the copy on disk came from a commit at least as new as ours (ISO times in UTC compare as text)."""
    m = STAMP.match(existing)
    return bool(m) and m.group(2) >= when


def share(folder: Path = SHARED) -> list[str]:
    ref = "origin/main" if _git("rev-parse", "--verify", "-q", "origin/main") else "HEAD"
    sha = (_git("rev-parse", "--short", ref) or "").strip()
    when = (_git("log", "-1", "--format=%cd", "--date=format-local:%Y-%m-%dT%H:%M:%SZ", ref) or "").strip()
    if not sha or not when or not folder.is_dir():
        return []
    written = []
    for name in DOCS:
        body = _git("show", f"{ref}:{name}")
        target = folder / name
        if body is None or (target.exists() and newer(target.read_text(encoding="utf-8"), when)):
            continue
        target.write_text(f"<!-- 자동 사본: 저장소 main {sha} {when} · 여기를 고치지 말고 저장소 파일을 고칠 것 "
                          f"(scripts/session_notes.py) -->\n{body}", encoding="utf-8")
        written.append(name)
    return written


def main() -> int:
    try:
        share()
        gone = expired((ROOT / "AGENTS.md").read_text(encoding="utf-8"), datetime.now(KST).date())
        if gone:
            print("만료일이 지난 규칙이 AGENTS.md에 남아 있다. 지우고 뒷일을 사용자와 정할 것: " + " / ".join(gone))
    except Exception as e:  # a note, never a blocker
        print(f"session_notes: {type(e).__name__}: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
