"""How far each goal in goals.json is from its target, read from bench/ledger.jsonl (not from anyone's report).

    python3 scripts/goal_gap.py            # table, then STATUS line and what to do next
    python3 scripts/goal_gap.py --json     # same, for scripts
    python3 scripts/goal_gap.py --check    # exit 1 while any goal is unmet
    python3 scripts/goal_gap.py --share    # also write /mnt/project-files/v2/goal_gap.txt and the ops/ copy that
                                           # the hourly check runs (scripts/hourly_check.py); bench.ledger runs this
                                           # after every measurement, so the copy is never older than the last run

"Done" means every goal met on the latest real run (not a dump, not a proxy answer, frozen bench, committed code).
A goal marked "wish": true is always shown but never decides "done" (2026-11-28 user: strict count is a wish).
A missing or untrusted measurement is never met; a newer proxy run is only shown. Old runs get an age note. Standard library only, so it runs from a SessionStart hook or a scheduled check without uv.
"""

from __future__ import annotations

import ast
import json
import os
import shutil
import statistics
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHARED = Path("/mnt/project-files/v2/goal_gap.txt")
OPS = SHARED.parent / "ops"


def read_caps(budget_py: Path) -> dict:
    """CAP and DAY_CAPS from bench/budget.py, read as text (budget.py imports the API client; this stays stdlib)."""
    vals = {}
    for node in ast.parse(budget_py.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            if node.targets[0].id in ("CAP", "DAY_CAPS"):
                vals[node.targets[0].id] = ast.literal_eval(node.value)
    return {"default": vals["CAP"], "days": vals.get("DAY_CAPS", {})}


def _git(*args: str) -> str:
    try:
        r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=30,
                           env={**os.environ, "TZ": "UTC"})
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout if r.returncode == 0 else ""


def share_code(ops: Path | None = None) -> str:
    """The check's code in the shared folder is main's: whichever branch measured last used to copy its own files
    there, so an older branch put back an older check (11-28). Taken from origin/main, stamped with that commit's
    time, and never written over a copy from a newer commit. Without origin/main (a bare copy of the files) the
    files here are copied as before. Returns what it did, for tests."""
    ops = ops or OPS
    names = ("goal_gap.py", "hourly_check.py")
    when = _git("log", "-1", "--format=%cd", "--date=format-local:%Y-%m-%dT%H:%M:%SZ", "origin/main").strip()
    if not when:
        for name in names:
            shutil.copyfile(ROOT / "scripts" / name, ops / name)
        return "copied this checkout's files (no origin/main)"
    stamp = ops / "code_from.json"
    try:
        if json.loads(stamp.read_text(encoding="utf-8"))["when"] > when:
            return "kept the newer copy"
    except (OSError, ValueError, KeyError):
        pass
    bodies = {name: _git("show", f"origin/main:scripts/{name}") for name in names}
    if not all(bodies.values()):
        return "origin/main has no such file yet"
    for name, body in bodies.items():
        (ops / name).write_text(body, encoding="utf-8")
    stamp.write_text(json.dumps({"sha": _git("rev-parse", "--short", "origin/main").strip(), "when": when}) + "\n",
                     encoding="utf-8")
    return "copied origin/main's files"


def share_ops() -> None:
    """Copy what the hourly check needs to the shared folder: it runs there, without the repository."""
    OPS.mkdir(exist_ok=True)
    share_code()
    shutil.copyfile(ROOT / "goals.json", OPS / "goals.json")
    (OPS / "caps.json").write_text(json.dumps(read_caps(ROOT / "bench" / "budget.py")) + "\n", encoding="utf-8")
    try:  # merges since the last retro (ops/retro.json), for the hourly check's RETRO line
        subprocess.run([sys.executable, str(ROOT / "scripts" / "retro_due.py"), "--share"], cwd=ROOT,
                       capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        pass  # the count is a reminder; CI's review job counts again on every PR


def _value(row: dict, metric: str):
    if metric == "strict":
        s = row.get("strict") or {}
        return s.get("맞음") if sum(v or 0 for v in s.values()) else None  # all zero = strict grading did not run
    return row.get(metric)


def _ts(row: dict) -> datetime:
    return datetime.strptime(row["ts"], "%Y-%m-%dT%H:%M:%S%z")  # bench.ledger's format; works on Python 3.9 too


def _is_proxy(r: dict, rows: list[dict]) -> bool:
    """Stand-in answers: a --proxy run, or a replay of a given answers file that no product (non-proxy) dump wrote.
    A real run split over days is a product dump and then a replay of that dump's answers.jsonl, so it stays
    product; a file of unknown origin is not trusted as product (11-28: n4_rb4 replayed proxy answers this way)."""
    args = r.get("args") or {}
    if args.get("proxy"):
        return True
    given = args.get("answers")
    if not given:
        return False
    def norm(p: str) -> str:  # text compare, so a Windows check of a ledger written on Linux still matches
        return str(p).replace("\\", "/").rstrip("/")
    folder = norm(given).rsplit("/", 1)[0]
    all_dumps = [d for d in rows if ((d.get("args") or {}).get("offline") or ["", ""])[:1] == ["dump"]]
    dumps = [d for d in all_dumps if norm((d["args"]["offline"] + [""])[1]) == folder]
    if dumps:
        return any((d.get("args") or {}).get("proxy") for d in dumps)
    return not _stitched_from_product(given, [d for d in all_dumps if not (d.get("args") or {}).get("proxy")])


def _answers(path: str) -> set | None:
    try:
        with open(path, encoding="utf-8") as f:
            return {(j.get("id"), j.get("answer")) for j in map(json.loads, filter(str.strip, f))}
    except (OSError, ValueError):
        return None


def _stitched_from_product(given: str, product_dumps: list[dict]) -> bool:
    """A real run split over days is replayed from one file stitched from several product dumps' answers
    (11-28: real_p12 = p1 + p2). It is product only if every (id, answer) of it is found, word for word, in the
    answers of product dumps; an unreadable file is not trusted."""
    mine = _answers(given)
    if not mine:
        return False
    found = set()
    for d in product_dumps:
        found |= _answers(str(d["args"]["offline"][1]).rstrip("/\\") + "/answers.jsonl") or set()
    return mine <= found


def _trusted(r: dict) -> bool:
    """Measured on the frozen bench with committed code: only such a run can meet a goal."""
    return bool(r.get("bench_frozen") and not r.get("dirty"))


def _measured(rows: list[dict], goal: dict, proxy: bool) -> list[dict]:
    """Runs of the goal's set: dump runs only write requests, their replay is the measurement. proxy=False keeps
    runs whose answers came from the product, proxy=True the subscription-worker stand-in answers."""
    out = []
    for r in rows:
        args = r.get("args") or {}
        if args.get("set") != goal["set"] or r.get("cases") != goal["cases"] or _is_proxy(r, rows) != proxy:
            continue
        if ((args.get("offline") or [""])[0]) == "dump" or _value(r, goal["metric"]) is None:
            continue
        if len(r.get("errors") or []) >= (r.get("cases") or 0):  # every case errored: nothing was measured
            continue
        out.append(r)
    return out


def gaps(goals: dict, rows: list[dict], now: datetime) -> dict:
    result = []
    for g in goals["goals"]:
        runs = _measured(rows, g, proxy=False)
        proxies = _measured(rows, g, proxy=True)
        item = {"id": g["id"], "what": g["what"], "target": g["target"], "next": g.get("next", ""),
                "lower_is_better": bool(g.get("lower_is_better")), "wish": bool(g.get("wish"))}
        if not runs:
            item |= {"current": None, "met": False, "gap": 1.0, "note": "제품 측정 없음"}
            result.append(item)
            continue
        latest = max(runs, key=_ts)
        trusted = _trusted(latest)
        named = [r for r in runs if r["label"] == latest["label"]]
        # A label is only a name. Averaging every run that carries it let a run on uncommitted code decide "done"
        # (11-28 outside review: an uncommitted 10 then a clean 4 under one label gave ALL_MET at 7). So the latest
        # run is averaged only with runs as trustworthy as it is, made on the same bench freeze.
        same = [r for r in named if _trusted(r) == trusted and r.get("freeze") == latest.get("freeze")]
        vals = [_value(r, g["metric"]) for r in same]
        cur = statistics.mean(vals)
        reached = cur <= g["target"] if item["lower_is_better"] else cur >= g["target"]
        met = bool(reached and trusted)
        # reached but untrusted (changed bench, uncommitted code): smallest gap, only a clean re-run is left
        gap = 0.0 if met else 0.01 if reached else max(abs(g["target"] - cur) / abs(g["target"]), 0.01)
        age_h = (now - _ts(latest)).total_seconds() / 3600
        note = f"{latest['label']} {len(same)}판"
        if len(same) > 1:
            note += f" 범위 {min(vals)}-{max(vals)}"
        if len(named) > len(same):
            note += f" · 같은 이름의 다른 판 {len(named) - len(same)}개는 뺌(커밋 안 한 코드·바뀐 검수대·다른 동결판)"
        errs = len(latest.get("errors") or [])
        if errs:  # errored cases count as unsolved, so the number can only be too low; still say so
            note += f" · 오류 {errs}/{latest.get('cases')}"
        if (latest.get("args") or {}).get("answers"):  # a product dump's answers replayed (split real run)
            note += " · 제품 답 파일을 다시 채점한 판"
        if not trusted:
            note += " · 바뀐 검수대나 커밋 안 한 코드에서 잼(목표에 닿아도 달성으로 안 침)"
        if age_h > goals.get("stale_hours", 24):
            note += f" · {age_h:.0f}시간 전 측정"
        newer = [r for r in proxies if _ts(r) > _ts(latest)]
        if newer:
            p = max(newer, key=_ts)
            note += f" · 그 뒤 대리 측정 {p['label']} {_value(p, g['metric'])}(달성 판정엔 안 씀)"
        item |= {"current": round(cur, 2), "met": met, "gap": round(gap, 3), "note": note,
                 "age_hours": round(age_h, 1), "stale": age_h > goals.get("stale_hours", 24)}
        result.append(item)
    unmet = sorted((i for i in result if not i["met"] and not i["wish"]), key=lambda i: -i["gap"])
    return {"made": now.strftime("%Y-%m-%d %H:%M UTC"), "goals": result, "status": "WORK_REMAINS" if unmet else "ALL_MET", "biggest": unmet[0] if unmet else None}


def load_rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def render(report: dict) -> str:
    lines = [f"목표 대비 차이 (goals.json, 숫자는 bench/ledger.jsonl, {report['made']} 계산):"]
    for i in report["goals"]:
        cur = "—" if i["current"] is None else i["current"]
        mark = "✓" if i["met"] else ("·" if i["wish"] else "✗")
        kind = "바람(판정에 안 씀)" if i["wish"] else "목표"
        lines.append(f"  {mark} {i['id']}: {cur} / {kind} {i['target']} ({i['note']})")
    b = report["biggest"]
    if b:
        lines.append(f"STATUS: WORK_REMAINS · 가장 큰 차이 {b['id']} ({b['current']} / {b['target']})")
        if not b["met"] and b["current"] is not None and b["gap"] == 0.01:
            lines.append("(숫자는 닿았지만 동결된 검수대·커밋한 코드로 다시 재야 달성)")
        lines.append(f"다음: {b['next']}")
        lines.append("스레드가 '다 됐다'·'다시 잴 필요 없음'이라 해도 이 줄이 WORK_REMAINS면 일이 남은 것이다.")
    else:
        lines.append("STATUS: ALL_MET · BACKLOG.md 다음 단계로")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    goals = json.loads((ROOT / "goals.json").read_text(encoding="utf-8"))
    report = gaps(goals, load_rows(ROOT / "bench" / "ledger.jsonl"), datetime.now(timezone.utc))
    text = render(report)
    print(json.dumps(report, ensure_ascii=False, indent=1) if "--json" in argv else text)
    if "--share" in argv and SHARED.parent.is_dir():
        SHARED.write_text(text + "\n", encoding="utf-8")
        share_ops()
    return 1 if "--check" in argv and report["status"] != "ALL_MET" else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
