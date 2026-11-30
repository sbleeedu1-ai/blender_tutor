"""Measure an answer engine on the bench: answer -> translate -> replay in Blender -> checks.

    uv run python -m bench.evaluate                     # all dev cases with the default engine
    uv run python -m bench.evaluate Q01 Q07 --model claude-sonnet-5-5
    uv run python -m bench.evaluate --answers runs/old/answers.jsonl   # score given answers (e.g. the old product)

Writes runs/<time>_eval_<label>/ : per case answer.md, actions.json, result.json, screenshots; summary.json.
Solved rate counts every case: scene cases by Blender checks, advice/unknown cases by a text judge.
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import hashlib
import json
import re
import statistics
import sys
import threading
import time
from pathlib import Path

from bench import budget, ledger, strict
from bench import translate as tr_mod
from bench.cases import RUNS, all_ids, job_for, load, play, scene_dir
from bench.run import jobs, run_job
from bench.translate import translate
from engine.answer import Trace, cost

ROOT = Path(__file__).resolve().parent.parent
STATE_CACHE = RUNS / "state_cache"
JUDGE_MODEL = "claude-opus-5-5"
CORRECTIONS = (Path(__file__).resolve().parent.parent / "content" / "corrections.md").read_text(encoding="utf-8")
_lock = threading.Lock()


# The add-on lists vertex coordinates only for meshes up to describe()'s default (60). A person following the answer
# sees every vertex on screen, so the translator, which stands in for that person, gets them up to SCREEN_VERTS;
# without them it could not do "Alt+click the inner rim loop" and marked the step unclear (11-28: D04 D05 D06 E02).
PRODUCT_VERTS = 60
SCREEN_VERTS = 500


def product_state(state: dict) -> dict:
    """The state as the add-on reads it: the same dict without coordinates of meshes over PRODUCT_VERTS."""
    objs = [{k: v for k, v in o.items() if not (k == "verts" and len(v) > PRODUCT_VERTS)}
            for o in state.get("objects", [])]
    return {**state, "objects": objs} if "objects" in state else state


def case_state(case: dict) -> dict:
    """The scene after setup, described inside Blender with coordinates up to SCREEN_VERTS (the translator's view).
    What the answer engine and the strict grader get is product_state() of it."""
    # describe.py is in the key: a change to what it reads must not serve states read by the old one
    describe = hashlib.sha1((ROOT / "bench" / "blender" / "describe.py").read_bytes()).hexdigest()
    key = hashlib.sha1(json.dumps([case.get("scene"), case.get("setup"), case.get("language"), describe, SCREEN_VERTS],
                                  sort_keys=True).encode()).hexdigest()[:12]
    path = STATE_CACHE / f"{case['id']}_{key}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    job = job_for(case, [], probe=f"describe(max_verts={SCREEN_VERTS})", screens=False)
    job["checks"] = []
    res = run_job(job, STATE_CACHE / f"{case['id']}_{key}_run")
    if res.get("error") or "probe" not in res:
        raise RuntimeError(f"state of {case['id']} failed: {res.get('error')}")
    STATE_CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(res["probe"], ensure_ascii=False), encoding="utf-8")
    return res["probe"]


JUDGE = """You grade one answer of a Blender beginner helper. Be strict and literal; do not reward length.
The question, what a right answer must get across (must), and the answer follow.
kind=advice: solved only if the answer clearly states every "must" point (same meaning; wording may differ) and says \
nothing that contradicts them or would mislead a beginner.
kind=unknown: solved only if the answer says plainly that the manual / Blender does not cover it (or that it does not \
know) and does not present invented facts as certain.
Reply with only JSON: {"solved": true|false, "missing": ["must points not covered"], "why": "<one Korean sentence>"}"""


def judge(case: dict, answer: str, client) -> dict | None:
    must = case.get("must") or case.get("core") or []
    user = (f"kind={case['kind']}\n<question>\n{case['question']}\n</question>\n<must>\n"
            + "\n".join(f"- {m}" for m in must) + f"\n</must>\n<answer>\n{answer}\n</answer>")
    system = JUDGE + "\n\nFacts checked on the Blender 5.2 screen (trust these over memory):\n" + CORRECTIONS
    if OFFLINE is not None:  # on the subscription like the translator; None while dumping
        text = offline(f"{case['id']}.judge", system, user)
        return None if text is None else {**json.loads(text[text.find("{"): text.rfind("}") + 1]),
                                          "dollars": 0.0, "offline": True}
    r = client.messages.create(model=JUDGE_MODEL, max_tokens=4000, output_config={"effort": "medium"},
                               system=system, messages=[{"role": "user", "content": user}])
    text = next((b.text for b in r.content if b.type == "text"), "{}")
    out = json.loads(text[text.find("{"): text.rfind("}") + 1])
    out["dollars"] = cost(JUDGE_MODEL, r.usage)
    return out


# Translator and strict grader can run outside the API (Claude sessions on the subscription, same prompts):
# ("dump", dir) writes each request to dir and skips Blender; ("replay", dir) reads the replies from dir.
OFFLINE: tuple[str, Path] | None = None
# AGENTS.md: a subscription worker's folder never says it is a test (it may answer differently if it knows)
TELLING = ("bench", "eval", "check", "proxy", "holdout")


def telling(folder: Path) -> list[str]:
    """Words in a worker folder's path that give away what the work is for."""
    return [w for w in TELLING if w in folder.as_posix().lower()]


def progress_line(rec: dict, set_: str, done: int, total: int, errors: int = 0) -> str:
    """What a finished case prints. From the check set only the count is looked at, never which case failed or
    why (AGENTS.md), so its lines carry no case id or result; the details stay in the run folder. How many cases
    broke (an exception, not a wrong answer) is shown, so a run that is failing wholesale can be stopped."""
    if set_ == "check":
        return f"check {done}/{total}" + (f" · broken {errors}" if errors else "")
    return json.dumps({k: rec.get(k) for k in ("id", "kind", "solved", "failed_checks", "step_errors", "tool_limit",
                                               "first_text", "error")}
                      | {"strict": (rec.get("strict") or {}).get("verdict")}, ensure_ascii=False)


def offline(key: str, system: str, user: str) -> str | None:
    mode, folder = OFFLINE
    reply = folder / f"{key}.out.txt"
    if reply.exists():  # a dump re-run picks up what is already answered (proxy answers, then their grading)
        return reply.read_text(encoding="utf-8")
    if mode == "dump":
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{key.split('.')[1]}.system.md").write_text(system, encoding="utf-8")
        (folder / f"{key}.in.md").write_text(user, encoding="utf-8")
        return None
    return reply.read_text(encoding="utf-8")


def strict_grade(case: dict, answer: str, state, client) -> dict | None:
    if OFFLINE is None:
        return strict.grade(case, answer, state, client)
    text = offline(f"{case['id']}.strict", strict.SYSTEM, strict.request(case, answer, state))
    return None if text is None else {**strict.parse(text), "dollars": 0.0, "offline": True}


def score_case(case: dict, answer: str, out: Path, client) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    (out / "answer.md").write_text(answer, encoding="utf-8")
    kind = case.get("kind", "scene")
    rec = {"id": case["id"], "kind": kind}
    if kind != "scene":
        j = judge(case, answer, client)
        if j is None:
            return {**rec, "pending": True}
        rec.update(solved=bool(j.get("solved")), judge=j)
        return rec
    state = case_state(case)
    if OFFLINE is None:
        tr = translate(case["question"], answer, state, client, files=run_files(case))
    else:
        text = offline(f"{case['id']}.translate", tr_mod.SYSTEM,
                       tr_mod.request(case["question"], answer, state, run_files(case)))
        if text is None:
            return {**rec, "pending": True}
        tr = {**tr_mod.parse(text), "dollars": 0.0, "offline": True}
    (out / "actions.json").write_text(json.dumps(tr, ensure_ascii=False, indent=1), encoding="utf-8")
    res = play(case, tr.get("actions", []), out / "blender", screens=True)
    rec.update(
        solved=res["passed"],
        failed_checks=[c["name"] for c in res.get("checks", []) if not c["ok"]],
        step_errors=[s.get("error") for s in res.get("steps", []) if not s.get("ok")],
        tool_limit=any("tool limit:" in (s.get("error") or "") for s in res.get("steps", [])),
        translator_notes=tr.get("notes"),
        translate_dollars=tr.get("dollars"),
    )
    if res.get("error"):
        rec["blender_error"] = res["error"][-500:]
    return rec


def run_files(case: dict) -> list[str]:
    """Files the translator may name: the scene folder's files (the .blend is the open file; the others are
    copied into the run folder) and files the setup made. Never names from the checks: a person following the
    answer does not know what the grader looks for."""
    names = []
    folder = scene_dir(case["scene"]) if case.get("scene") else None
    if folder and folder.is_dir():
        for p in sorted(folder.iterdir()):
            if p.suffix == ".blend":
                names.append(f"{p.name} (the open file)")
            elif p.is_file() and not p.suffix.startswith(".blend"):
                names.append(p.name)
    for a in case.get("setup") or []:  # files the setup made before the question (an FBX from another program)
        path = (a.get("props") or {}).get("filepath")
        if path and Path(path).name not in names:
            names.append(Path(path).name)
    return names


_MARKER = re.compile(r"^(<{7} |={7}$|>{7} )", re.M)
CODE_DIRS = ("engine", "bench", "content", "addon")


def conflicted(root: Path = ROOT) -> list[str]:
    """Files with merge-conflict markers: a run on them measures broken code (11-26, two replays died mid-merge)."""
    out = []
    for d in CODE_DIRS:
        for p in sorted((root / d).rglob("*")):
            if p.suffix in (".py", ".json", ".md", ".toml") and p.is_file() and _MARKER.search(p.read_text(encoding="utf-8")):
                out.append(p.relative_to(root).as_posix())
    return out


def answer_with_engine(engine, case: dict, state: dict) -> tuple[str, dict]:
    history = case.get("history") or []
    text = engine.answer(case["question"], state, history)
    t = engine.last
    return text, {"first_text": t.marks.get("first_text"), "done": t.marks.get("done"), "dollars": round(t.dollars, 6),
                  "chunks": [c["url"] for c in t.chunks], "terms": t.queries, "cards": t.cards,
                  "marks": dict(t.marks), "usage": t.usage}  # where the first-text seconds go (terms, embedded, ...)


def answer_by_proxy(engine, case: dict, state: dict, hint: str | None = None) -> tuple[str | None, dict]:
    """The engine's own search and prompt, answered outside the API (a subscription worker): for comparing
    fixes for free. Not the product's number: the worker is not the product's model and settings."""
    history = case.get("history") or []
    trace = engine._local.trace = Trace(route="proxy")
    chunks = engine.retrieve(case["question"], history, trace)
    msgs = engine.messages(case["question"], state, history, chunks)
    user = "\n\n".join(f"<{m['role']}>\n{m['content']}\n</{m['role']}>" if m is not msgs[-1] else m["content"]
                       for m in msgs)
    if hint:  # --hint: the cause is told, the fix is not (does the answer fail on the cause or on the operation?)
        user += f"\n\n<known_cause>\n{hint}\n</known_cause>"
    text = offline(f"{case['id']}.answer", engine.system, user)
    return text, {"dollars": round(trace.dollars, 6), "chunks": [c["url"] for c in trace.chunks],
                  "terms": trace.queries, "cards": trace.cards, "proxy": True}


def needs_expect(args) -> bool:
    """Every run that scores or spends needs a written expectation; only the free proxy dump that hands the
    prompts to workers does not (nothing is measured yet)."""
    return not (args.offline and args.offline[0] == "dump" and args.proxy)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--set", default="dev")
    ap.add_argument("--model", default="claude-sonnet-5-5")
    ap.add_argument("--effort")
    ap.add_argument("--thinking", help="adaptive | between_tools | disabled (default: per model)")
    ap.add_argument("--answers", help="jsonl of {id, answer} to score instead of running the engine")
    ap.add_argument("--label", default="")
    ap.add_argument("-j", type=int, default=3)
    ap.add_argument("--no-strict", action="store_true", help="skip the strict rubric grading of the answer text")
    ap.add_argument("--proxy", action="store_true",
                    help="with --offline: the answer itself is written outside the API (free comparison runs)")
    ap.add_argument("--over-cap", action="store_true",
                    help="run past the daily API cap; only after the user said yes to this run")
    ap.add_argument("--no-cards", action="store_true", help="answer without answer cards (ablation)")
    ap.add_argument("--offline", nargs=2, metavar=("dump|replay", "DIR"),
                    help="translator and strict grader outside the API: dump requests to DIR, or replay replies")
    ap.add_argument("--hint", help="json {id: one line}: the answer also gets this line as a known cause (a test of "
                                   "whether the cause or the operation is missing; never the product)")
    ap.add_argument("--expect", default="",
                    help="written before the run: the change you expect and the number that settles it "
                         "(e.g. 'Blender +3 or more vs st, strict not lower'); kept in the ledger row")
    args = ap.parse_args(argv)
    if needs_expect(args) and not args.expect.strip():
        ap.error("--expect: write the expected change and the number that settles it before measuring")
    if bad := conflicted():
        ap.error(f"merge-conflict markers in {bad}: finish the merge before measuring")
    if (args.offline and args.offline[0] == "replay" and not args.proxy and not args.answers
            and (Path(args.offline[1]) / "answers.jsonl").exists()):
        # 11-28: a replay of a real dump without --answers asked the API for new answers ($1.14 wasted)
        ap.error(f"{args.offline[1]} holds real answers: replay them with --answers {args.offline[1]}/answers.jsonl")
    if args.hint and not args.proxy:
        ap.error("--hint is a proxy-only test: the product never gets the cause")
    if args.proxy and not args.offline:
        ap.error("--proxy needs --offline")
    global OFFLINE
    if args.offline:
        if args.offline[0] not in ("dump", "replay"):
            ap.error("--offline takes dump or replay")
        OFFLINE = (args.offline[0], Path(args.offline[1]).resolve())
        if OFFLINE[0] == "dump" and (words := telling(OFFLINE[1])):
            ap.error(f"the worker folder {OFFLINE[1]} says what the work is for ({', '.join(words)}): "
                     "use a neutral name such as /mnt/project-files/v2/w/<random>")
    ids = args.ids or all_ids(args.set)
    stop = budget.check(len(ids), engine_answers=not args.answers and not args.proxy, offline=bool(args.offline),
                        strict=not args.no_strict)
    if stop and not args.over_cap:
        ap.error(stop)
    budget.OVER_CAP = args.over_cap
    label = args.label or (Path(args.answers).stem if args.answers else args.model)
    root = RUNS / f"{time.strftime('%Y%m%d_%H%M%S')}_eval_{label}"
    root.mkdir(parents=True, exist_ok=True)
    client = budget.client()
    given = {}
    if args.answers:
        for line in Path(args.answers).read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                given[r["id"]] = r
    engine = None
    if not args.answers:
        from engine.answer import Engine
        engine = Engine(model=args.model, effort=args.effort, thinking=args.thinking)
        engine.client = budget.client()  # the engine's own calls (search terms, answer) check the cap too
        if args.no_cards:
            engine.cards.cards = []
        engine.warm()

    hints = json.loads(Path(args.hint).read_text(encoding="utf-8")) if args.hint else {}

    def one(cid):
        case = load(cid, args.set)
        try:
            state = product_state(case_state(case))
            if engine and args.proxy:
                answer, timing = answer_by_proxy(engine, case, state, hints.get(cid))
                if answer is None:
                    return {"id": cid, "kind": case.get("kind"), "pending": True, **timing}
            elif engine:
                answer, timing = answer_with_engine(engine, case, state)
            else:
                answer, timing = given[cid]["answer"], {k: given[cid].get(k) for k in ("first_text", "dollars")}
            rec = score_case(case, answer, root / cid, client)
            rec.update(timing)
            rec["answer"] = answer
            if not args.no_strict:
                rec["strict"] = strict_grade(case, answer, state, client)
        except Exception:  # one broken case must not stop the run; it counts as not solved
            import traceback
            rec = {"id": cid, "kind": case.get("kind"), "solved": False, "error": traceback.format_exc()[-800:]}
        with _lock:
            done.append(bool(rec.get("error")))
            print(progress_line(rec, args.set, len(done), len(ids), sum(done)), flush=True)
        return rec

    done: list[bool] = []

    with cf.ThreadPoolExecutor(jobs(args.j)) as pool:
        recs = list(pool.map(one, ids))
    if OFFLINE and OFFLINE[0] == "dump":  # the replay scores these same answers
        (OFFLINE[1] / "answers.jsonl").write_text("\n".join(json.dumps(
            {k: r.get(k) for k in ("id", "answer", "first_text", "dollars")}, ensure_ascii=False)
            for r in recs if "answer" in r) + "\n", encoding="utf-8")
    (root / "records.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in recs), encoding="utf-8")
    solved = sum(r.get("solved", False) for r in recs)
    firsts = [r["first_text"] for r in recs if r.get("first_text")]
    dollars = [r["dollars"] for r in recs if r.get("dollars") is not None]
    by_kind = {}
    for r in recs:
        k = by_kind.setdefault(r.get("kind") or "?", [0, 0])
        k[0] += bool(r.get("solved"))
        k[1] += 1
    summary = {"label": label, "cases": len(recs), "solved": solved, "rate": round(solved / max(len(recs), 1), 3),
               "by_kind": by_kind, "first_text_median": statistics.median(firsts) if firsts else None,
               "dollars_per_question": round(statistics.mean(dollars), 5) if dollars else None,
               "tool_limit": [r["id"] for r in recs if r.get("tool_limit")],
               "strict": {v: sum((r.get("strict") or {}).get("verdict") == v for r in recs) for v in ("맞음", "부분", "틀림")},
               "both": sum(bool(r.get("solved")) and (r.get("strict") or {}).get("verdict") == "맞음" for r in recs),
               "strict_dollars": round(sum((r.get("strict") or {}).get("dollars", 0) for r in recs), 3),
               "translate_dollars": round(sum(r.get("translate_dollars") or 0 for r in recs), 3),
               "errors": [r["id"] for r in recs if r.get("error")]}
    summary["api_dollars"] = round(  # new spending of this run (given or proxy answers were paid for before or not at all)
        (sum(r.get("dollars") or 0 for r in recs) if engine and not args.proxy else 0)
        + sum((r.get("judge") or {}).get("dollars", 0) for r in recs)
        + summary["strict_dollars"] + summary["translate_dollars"], 4)
    if OFFLINE and OFFLINE[0] == "replay" and args.set not in ("check",) and "holdout" not in args.set:
        from bench import spotcheck  # every subscription grading leaves a prompt for an outside spot-check
        spotcheck.make(OFFLINE[1])
    (root / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    row = ledger.append(summary, root, {k: v for k, v in vars(args).items() if k != "ids"} | {"ids": len(ids)})
    budget.log_spend(row["ts"], root.name, args.model if engine and not args.proxy else JUDGE_MODEL,
                     summary["api_dollars"])
    print(json.dumps(summary, ensure_ascii=False))
    print(f"runs in {root}")


if __name__ == "__main__":
    sys.exit(main())
