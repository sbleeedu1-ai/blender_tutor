"""Every bench run leaves one line in bench/ledger.jsonl (committed, append-only), so a reported number can be
checked against all the runs that were made, not only the best one.

    uv run python -m bench.ledger            # per label: runs, mean and range of solved, strict 맞음, both
    uv run python -m bench.ledger v2_cards   # only labels containing this text

Report numbers from this output, as it is (2026-11-28): every line says where the answers came from (실측 = the
product answered through the API, 대리 = a subscription worker stood in, 주어진 답 = an answers file was scored),
marks a single run as 1판, and says when the runs of one label were made on different bench freezes.

tests/test_ledger.py fails when an earlier line is changed or removed.

Every row is also appended to /mnt/project-files/v2/ops/ledger_all.jsonl (when that folder is there), because rows
on a thread's branch reach main only when it merges, and the hourly check must see a run the hour it is made.
"""

from __future__ import annotations

import hashlib
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "bench" / "ledger.jsonl"


def _git(*args: str) -> str:
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def dirty() -> bool:
    """Uncommitted changes to tracked files, leaving out this ledger itself: every run appends a row,
    so counting it marked each run after the first in a session as uncommitted code (11-28: real_p2 at
    89da44b had only ledger rows changed and was still written dirty, so goal_gap would not trust it)."""
    return bool(_git("status", "--porcelain", "--untracked-files=no", "--", ".", ":!bench/ledger.jsonl"))


def append(summary: dict, run_dir: Path, args: dict) -> dict:
    """Called by bench.evaluate at the end of every run."""
    from bench.freeze import comparable, current, diff, recorded
    now = current()
    row = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "commit": _git("rev-parse", "--short", "HEAD"),
           "branch": _git("branch", "--show-current"),  # the hourly check tells the score thread's runs apart
           "dirty": dirty(),
           "bench_frozen": not diff(comparable(recorded()[1], now), now), "freeze": freeze_id(), "run": run_dir.name, "args": args,
           **{k: summary.get(k) for k in ("label", "cases", "solved", "rate", "both", "strict",
                                          "first_text_median", "dollars_per_question", "api_dollars", "errors")}}
    with LEDGER.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    share(row)
    return row


SHARED_OPS = Path("/mnt/project-files/v2/ops")


def share(row: dict, ops: Path = SHARED_OPS) -> None:
    """Mirror the row for the hourly check and refresh goal_gap.txt; never fails a run."""
    if not ops.parent.is_dir():
        return
    try:
        ops.mkdir(exist_ok=True)
        with (ops / "ledger_all.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        subprocess.run([sys.executable, str(ROOT / "scripts" / "goal_gap.py"), "--share"], cwd=ROOT,
                       capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        print(f"ledger: shared copy failed ({e}); the hourly check will not see this run yet")


def freeze_id() -> str:
    """Short name of the bench freeze a run was made on: runs on different freezes are not comparable."""
    from bench.freeze import recorded
    return hashlib.sha256(json.dumps(recorded()[1], sort_keys=True).encode()).hexdigest()[:8]


def kind(row: dict) -> str:
    """Where the answers came from. Only 실측 is the product's own number."""
    a = row.get("args") or {}
    return "대리" if a.get("proxy") else "주어진 답" if a.get("answers") else "실측"


def rows() -> list[dict]:
    if not LEDGER.exists():
        return []
    return [json.loads(line) for line in LEDGER.read_text(encoding="utf-8").splitlines() if line.strip()]


def report(match: str = "") -> list[str]:
    groups: dict[tuple, list[dict]] = {}
    for r in rows():
        if (((r.get("args") or {}).get("offline") or [""])[0]) == "dump":
            continue  # a dump only writes requests; its replay is the measured run
        if match in r["label"]:
            groups.setdefault((r["label"], r["cases"], (r.get("args") or {}).get("set")), []).append(r)
    out = []
    for (label, cases, set_), rs in groups.items():
        def stat(vals):
            return f"mean {statistics.mean(vals):.1f} range {min(vals)}-{max(vals)}"
        solved = [r["solved"] for r in rs]
        both = [r["both"] for r in rs if r.get("both") is not None]
        strict = [(r.get("strict") or {}).get("맞음") for r in rs if r.get("strict")]
        unfrozen = sum(not r.get("bench_frozen") or r.get("dirty") for r in rs)
        kinds = "/".join(sorted({kind(r) for r in rs}))
        freezes = {r.get("freeze") for r in rs if r.get("freeze")}
        out.append(f"{label} [{set_} {cases} cases · {kinds}] runs {len(rs)}{' (1판)' if len(rs) == 1 else ''}"
                   f" · solved {stat(solved)}"
                   + (f" · strict 맞음 {stat(strict)}" if strict else "") + (f" · both {stat(both)}" if both else "")
                   + (f" · {unfrozen} run(s) on changed bench or uncommitted code" if unfrozen else "")
                   + (f" · {len(freezes)} bench freezes mixed (not comparable)" if len(freezes) > 1 else ""))
    return out


if __name__ == "__main__":
    print("\n".join(report(sys.argv[1] if len(sys.argv) > 1 else "")) or "no runs")
