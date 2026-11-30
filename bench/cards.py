"""Check answer cards (content/cards/*.json) in Blender: the card's own steps, played as bench actions, must
reach the checks, and doing nothing must not.

    uv run python -m bench.cards validate [ids] [-j 2]
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import sys
import time
from pathlib import Path

from bench.cases import RUNS, play
from bench.run import jobs

CARDS = Path(__file__).resolve().parent.parent / "content" / "cards"


def load(card_id: str) -> dict:
    return json.loads((CARDS / f"{card_id}.json").read_text(encoding="utf-8"))


def all_ids() -> list[str]:
    return sorted(p.stem for p in CARDS.glob("*.json"))


def as_case(card: dict) -> dict:
    b = card["bench"]
    return {"id": card["id"], "scene": b.get("scene"), "setup": b.get("setup") or [], "checks": b["checks"],
            "language": b.get("language", "en_US")}


def validate(card: dict, out_root: Path) -> dict:
    case = as_case(card)
    out = out_root / card["id"]
    steps = play(case, card["bench"]["actions"], out / "steps", screens=False)
    nothing = play(case, [], out / "nothing", screens=False)
    return {"id": card["id"], "steps_pass": steps["passed"], "nothing_fails": not nothing["passed"],
            "sound": steps["passed"] and not nothing["passed"],
            "failed_checks": [c["name"] for c in steps.get("checks", []) if not c["ok"]],
            "step_errors": [s.get("error") for s in steps.get("steps", []) + steps.get("setup_steps", [])
                            if not s.get("ok")],
            "error": (steps.get("error") or "")[-300:] or None}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["validate"])
    ap.add_argument("ids", nargs="*")
    ap.add_argument("-j", type=int, default=2)
    args = ap.parse_args(argv)
    ids = args.ids or all_ids()
    root = RUNS / f"{time.strftime('%Y%m%d_%H%M%S')}_cards"
    with cf.ThreadPoolExecutor(jobs(args.j)) as pool:
        recs = list(pool.map(lambda i: validate(load(i), root), ids))
    for r in recs:
        print(json.dumps(r, ensure_ascii=False))
    bad = [r["id"] for r in recs if not r["sound"]]
    print(f"{len(recs) - len(bad)}/{len(recs)} sound" + (f"; not sound: {' '.join(bad)}" if bad else ""))
    print(f"runs in {root}")


if __name__ == "__main__":
    sys.exit(main())
