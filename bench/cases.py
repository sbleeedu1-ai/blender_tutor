"""Bench cases: a question, its starting scene, and checks for "the user's problem is solved".

A case file (content/bench/<set>/<id>.json):

    {
      "id": "Q01", "question": "...", "core": ["what a right answer must get across"], "refs": [manual urls],
      "scene": "tip_one_left",          # content/bench/scenes/<scene>/*.blend (null = factory startup)
      "language": "en_US",              # UI language the asker sees
      "kind": "scene" | "advice" | "unknown",
      "setup":  [actions],              # played before the answer, e.g. to rebuild undo history
      "checks": [{"name": "...", "expr": "python over the scene"}],
      "good": {"name": [actions]},      # procedures that solve it: each must pass
      "bad":  {"name": [actions]},      # plausible wrong procedures: each must fail
      "history": [{"q": "...", "a": "..."}],   # earlier turns, for follow-up questions
      "notes": "why the checks are what they are"
    }

kind "advice": nothing to do in Blender (planning, engine rules); judged on the answer text against `core`.
kind "unknown": the manual does not cover it; solved when the answer says so instead of inventing steps.

    uv run python -m bench.cases validate Q01 Q02   # good passes, bad fails
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import sys
import time
from pathlib import Path

from bench import private
from bench.run import ROOT, MenuPending, jobs, passed, run_job

CONTENT = ROOT / "content" / "bench"
SCENES = CONTENT / "scenes"
RUNS = ROOT / "runs"


def set_dir(set_name: str) -> Path:
    """The check set is outside the repository (bench/private.py)."""
    where = private.content(set_name)
    if where is None:
        raise FileNotFoundError(f"set '{set_name}' is kept outside the repository: set BT_PRIVATE (bench/private.py)")
    return where


def scene_dir(name: str) -> Path:
    where = private.content("scenes", name)
    if where is None:
        raise FileNotFoundError(f"scene '{name}' is kept outside the repository: set BT_PRIVATE (bench/private.py)")
    return where / name


def case_path(case_id: str, set_name: str = "dev") -> Path:
    return set_dir(set_name) / f"{case_id}.json"


def load(case_id: str, set_name: str = "dev") -> dict:
    return json.loads(case_path(case_id, set_name).read_text(encoding="utf-8"))


def all_ids(set_name: str = "dev") -> list[str]:
    return sorted(p.stem for p in set_dir(set_name).glob("*.json"))


def scene_file(name: str | None) -> str | None:
    if not name:
        return None
    files = sorted(scene_dir(name).glob("*.blend"))
    if not files:
        raise FileNotFoundError(f"no .blend in {scene_dir(name)}")
    return str(files[0])


def job_for(case: dict, actions: list[dict], **extra) -> dict:
    return {
        "scene": scene_file(case.get("scene")),
        "language": case.get("language", "en_US"),
        "setup": case.get("setup", []),
        "actions": actions,
        "checks": case["checks"],
        **extra,
    }


def play(case: dict, actions: list[dict], out_dir: Path, **extra) -> dict:
    result = run_job(job_for(case, actions, **extra), out_dir)
    if result.get("pending"):  # a menu picture no worker has read yet: neither a pass nor a fail
        raise MenuPending(result["pending"])
    result["passed"] = passed(result)
    return result


def validate(case: dict, out_root: Path) -> dict:
    """Run every good and bad procedure. The case is sound when all good pass and all bad fail."""
    if case.get("kind", "scene") != "scene":
        return {"id": case["id"], "sound": True, "skipped": case.get("kind")}
    report = {"id": case["id"], "good": {}, "bad": {}}
    if not case.get("good"):
        report["problem"] = "no good procedure"
    runs = [("good", k, v) for k, v in case.get("good", {}).items()] + [
        ("bad", k, v) for k, v in case.get("bad", {}).items()] + [("bad", "do nothing", [])]
    for side, name, actions in runs:
        res = play(case, actions, out_root / case["id"] / f"{side}_{_slug(name)}", screens=False)
        report[side][name] = {
            "passed": res["passed"],
            "failed_checks": [c["name"] + (f" ({c['error']})" if c.get("error") else "")
                              for c in res.get("checks", []) if not c["ok"]],
            "step_errors": [s.get("error") for s in res.get("setup_steps", []) + res.get("steps", [])
                            if not s.get("ok")],
            "error": (res.get("error") or "")[-400:] or None,
        }
    report["sound"] = (not report.get("problem") and all(r["passed"] for r in report["good"].values())
                       and not any(r["passed"] for r in report["bad"].values()))
    return report


def _slug(text: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in text)[:40]


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate")
    v.add_argument("ids", nargs="*")
    v.add_argument("--set", default="dev")
    v.add_argument("-j", type=int, default=3)
    args = ap.parse_args(argv)
    ids = args.ids or all_ids(args.set)
    out_root = RUNS / time.strftime("%Y%m%d_%H%M%S_validate")
    with cf.ThreadPoolExecutor(jobs(args.j)) as pool:
        reports = list(pool.map(lambda i: validate(load(i, args.set), out_root), ids))
    for r in reports:
        print(json.dumps(r, ensure_ascii=False))
    bad = [r["id"] for r in reports if not r["sound"]]
    print(f"\n{len(reports) - len(bad)}/{len(reports)} sound" + (f"; not sound: {' '.join(bad)}" if bad else ""))
    print(f"runs in {out_root}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
