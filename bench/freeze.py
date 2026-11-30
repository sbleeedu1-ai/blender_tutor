"""The bench is frozen: the files that decide a score (checks, scenes, driver, translator, graders) are listed
with their hashes in bench/FROZEN. tests/test_bench_frozen.py fails when one changes without a new freeze.

    uv run python -m bench.freeze "why the bench had to change"

A new freeze rewrites the hash list and appends the reason and the changed files to the log at the top of the
file, so loosening a check shows up in the diff with its reason. After a freeze, re-measure every side you
compare (old product too) before reporting numbers again.

The guards have a second list, bench/GUARDS: the files that keep the rules (the daily cap, the goal numbers and
the "done" calculator, the tests that watch the bench, the ledger and the CI). They do not change a score, so
they need no re-measuring, but a change must be meant and leave its reason:

    uv run python -m bench.freeze --guards "why a guard had to change"

tests/test_guards_frozen.py fails otherwise (2026-11-28: the cap and the goal numbers are the user's to set;
before this a PR that edited them passed CI with no trace).
"""

from __future__ import annotations

import hashlib
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "bench" / "FROZEN"
PATTERNS = ["bench/*.py", "bench/blender/*.py", "bench/strict_rubric.md", "content/bench/**/*"]
NOT_MEASURE = {"bench/freeze.py", "bench/ledger.py", "bench/budget.py", "bench/spotcheck.py"}  # bookkeeping, does not change a score
GUARD_MANIFEST = ROOT / "bench" / "GUARDS"
PRIVATE_KEY = "private/check-set"  # bench/private.py KEY
GUARD_PATTERNS = ["bench/budget.py", "bench/freeze.py", "bench/ledger.py", "engine/spend.py", "goals.json",
                  "scripts/goal_gap.py", "scripts/hourly_check.py", ".github/workflows/ci.yml", ".github/workflows/hold.yml",
                  ".github/workflows/merge.yml", "scripts/merge_pr.py", "tests/test_merge_pr.py", ".claude/settings.json",
                  ".github/pull_request_template.md",
                  "scripts/retro_due.py", "tests/test_retro_due.py", "tests/test_spend.py", "tests/test_ci_wiring.py",
                  "tests/test_bench_frozen.py", "tests/test_guards_frozen.py", "tests/test_ledger.py",
                  "tests/test_pr_split.py", "tests/test_conflict_guard.py", "tests/test_spend_paths.py",
                  "tests/test_budget.py", "tests/test_goal_gap.py", "tests/test_hourly_check.py", "tests/test_no_secrets.py",
                  "tests/test_api_product_only.py", "tests/test_decisions.py", "scripts/review_packet.py"]


def _digest(p: Path) -> str:
    # text is hashed with LF line ends, so a Windows checkout (CRLF) gives the same hash; .blend files have NUL bytes
    raw = p.read_bytes()
    return hashlib.sha256(raw if b"\0" in raw else raw.replace(b"\r\n", b"\n")).hexdigest()


def _private_digest() -> str | None:
    """One hash over the check set kept outside the public repository (bench/private.py), so FROZEN lists no
    file name from it. None where the folder is not (GitHub CI)."""
    from bench import private
    base = private.folder()
    if base is None:
        return None
    files = sorted(p for kind in (private.SET, "scenes", "scene_scripts") for p in (base / kind).rglob("*")
                   if p.is_file() and p.suffix != ".blend1" and (kind == private.SET or p.relative_to(base / kind)
                                                                 .parts[0].startswith(private.PREFIX)))
    h = hashlib.sha256()
    for p in files:
        h.update(f"{p.relative_to(base).as_posix()}  {_digest(p)}\n".encode())
    return h.hexdigest()


def current(guards: bool = False) -> dict[str, str]:
    files = {p for pat in (GUARD_PATTERNS if guards else PATTERNS) for p in ROOT.glob(pat)
             if p.is_file() and "__pycache__" not in p.parts
             and p.suffix != ".blend1"}  # Blender's save backups: git-ignored, so CI never has them
    out = {}
    for p in sorted(files):
        rel = p.relative_to(ROOT).as_posix()
        if guards or rel not in NOT_MEASURE:
            out[rel] = _digest(p)
    if not guards and (digest := _private_digest()):
        out[PRIVATE_KEY] = digest
    return out


def comparable(old: dict[str, str], new: dict[str, str]) -> dict[str, str]:
    """Where the private check set is absent (GitHub CI), its recorded hash cannot be compared: leave it out."""
    return old if PRIVATE_KEY in new else {k: v for k, v in old.items() if k != PRIVATE_KEY}


def recorded(guards: bool = False) -> tuple[list[str], dict[str, str]]:
    log, hashes = [], {}
    manifest = GUARD_MANIFEST if guards else MANIFEST
    if manifest.exists():
        for line in manifest.read_text(encoding="utf-8").splitlines():
            if line.startswith("#"):
                log.append(line)
            elif line.strip():
                digest, rel = line.split("  ", 1)
                hashes[rel] = digest
    return log, hashes


def diff(old: dict[str, str], new: dict[str, str]) -> list[str]:
    return sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    guards = "--guards" in argv
    if guards:
        argv.remove("--guards")
    if not argv or not argv[0].strip():
        print('usage: python -m bench.freeze [--guards] "why the bench (or a guard) had to change"')
        return 2
    log, old = recorded(guards)
    new = current(guards)
    if not guards and PRIVATE_KEY in old and PRIVATE_KEY not in new:
        new[PRIVATE_KEY] = old[PRIVATE_KEY]  # frozen where the check set is absent: keep its recorded hash
    changed = diff(old, new)
    if old and not changed:
        print(("guards" if guards else "bench") + " unchanged; nothing to freeze")
        return 0
    reason = " ".join(argv).replace("\n", " ")
    log.append(f"# {time.strftime('%Y-%m-%d')} · {reason} · changed: {', '.join(changed) if old else 'first freeze'}")
    body = "\n".join(log + [f"{h}  {rel}" for rel, h in new.items()]) + "\n"
    (GUARD_MANIFEST if guards else MANIFEST).write_text(body, encoding="utf-8", newline="\n")
    print(f"froze {len(new)} files; changed {len(changed)}."
          + ("" if guards else " Re-measure every side you compare before reporting."))
    return 0


if __name__ == "__main__":
    sys.exit(main())
