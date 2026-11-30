"""Daily API cap for bench runs: the Anthropic balance is fixed (no top-ups, 11-26), so a run that would push
today's spending (KST day) over CAP stops before it starts. Over the cap only with the user's yes."""

from __future__ import annotations

import datetime as dt
import json

CAP = 1.0  # dollars per KST day unless DAY_CAPS names that day
# user plan 11-28: balance $7.94, demo $1.5 and final real measurement $2 kept apart, ~$4.4 for tests;
# Sat $2.3 (incl. $0.81 already spent), Sun $2.5, Mon $0.3, then the user decides on a top-up
# 11-28 17:39 KST user topped up $5 (balance $11.44) and said "오늘 상한 $6.3으로" for three real runs; demo/final kept apart
# 11-29 19:56 KST user: "추가 필요예산은 0.5달러로도 충분하다는거지?" (coordinator: Sun +$0.5 allowed) for the Haiku pick real run
# 11-30 08:29 KST user: "지금 4.5 달러 남았으니 3.5 달러 빼면 괜찮긴 하겠네 상한 올릴게 0.5로" (Mon, for the first-character test)
DAY_CAPS = {"2026-11-28": 6.3, "2026-11-29": 3.0, "2026-11-30": 0.5}
KST = dt.timezone(dt.timedelta(hours=9))


def cap_today(now: dt.datetime | None = None) -> float:
    day = (now or dt.datetime.now(KST)).astimezone(KST).date().isoformat()
    return DAY_CAPS.get(day, CAP)
# rough per-question API cost of each step, from the 11-26 runs (answer 0.024-0.026, judge ~0.006 per case)
# one line per paying run, read hourly by the project's self-maintenance check (outside the repo)
from engine.spend import LOG as SPEND_LOG  # noqa: E402

PER_QUESTION = {"answer": 0.03, "judge": 0.006, "translate": 0.02, "strict": 0.03}
OVER_CAP = False  # set only by `bench.evaluate --over-cap` (the user's yes)
IN_FLIGHT = 0.05  # dollars kept free under the cap: a call is logged only when it returns, so up to MAX_JOBS calls
# already on their way are not in `spent` yet (11-28: the day ended at $2.31 against a $2.30 cap)


UNKNOWN = (f"API cap: today's spending is unknown: no spend log at {SPEND_LOG}, or off the cloud no copy of today's "
           f"cloud log ({SPEND_LOG.stem}_cloud{SPEND_LOG.suffix}) next to it. Ask the user first.")


class CapReached(RuntimeError):
    pass


def guard() -> None:
    """Runs before every bench API call. The run-start check alone missed calls made outside bench.evaluate
    (11-26: menu reads during bench.cases/cards validate spent $0.07 after the day's cap was reached)."""
    if OVER_CAP:
        return
    spent = spent_today()
    if spent is None:
        raise CapReached(UNKNOWN)
    cap = cap_today()
    if spent + IN_FLIGHT >= cap:
        raise CapReached(f"API cap: spent ${spent:.2f} today (KST), within ${IN_FLIGHT:.2f} of ${cap:.2f} "
                         "(kept free for calls still running). Ask the user first.")


def client():
    """The only Anthropic client bench code uses: every call checks the daily cap first."""
    from engine.spend import anthropic_client
    return anthropic_client(guard=guard)


def kst_day(ts: str) -> dt.date:
    return dt.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S%z").astimezone(KST).date()


def row_dollars(r: dict) -> float:
    if r.get("api_dollars") is not None:
        return r["api_dollars"]
    a = r.get("args") or {}  # rows from before api_dollars: the engine's answers are the bulk
    return (r.get("cases") or 0) * (r.get("dollars_per_question") or 0) if not a.get("answers") else 0.0


def spent_today(now: dt.datetime | None = None) -> float | None:
    """Real spending from the per-call spend log (engine/spend.py) and the other machine's copied log, not the
    ledger's per-run estimates. Off the cloud (the Mac) the cloud log must have been copied in today, else the
    spending is unknown: on 11-30 the Mac test spent $0.23 not knowing the cloud had spent $0.26 of the $0.50."""
    from engine import spend
    day = (now or dt.datetime.now(KST)).astimezone(KST).date()
    if spend.LOG != spend._CLOUD and not any(
            dt.datetime.fromtimestamp(p.stat().st_mtime, KST).date() == day for p in spend.copies()):
        return None
    return spend.spent(day)


def estimate(n: int, *, engine_answers: bool, offline: bool, strict: bool) -> float:
    per = PER_QUESTION["answer"] if engine_answers else 0.0
    if not offline:
        per += PER_QUESTION["judge"] + PER_QUESTION["translate"] + (PER_QUESTION["strict"] if strict else 0)
    return n * per


def check(n: int, **kw) -> str | None:
    """None when the run fits under today's cap, else the reason to stop."""
    est = estimate(n, **kw)
    spent = spent_today()
    if est and spent is None:
        return UNKNOWN
    cap = cap_today()
    if est and spent + est > cap:
        return f"API cap: spent ${spent:.2f} today (KST) + this run ~${est:.2f} > ${cap:.2f}. Ask the user first."
    return None


def log_spend(ts: str, run: str, model: str, dollars: float) -> None:
    if dollars and SPEND_LOG.parent.is_dir():
        with SPEND_LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"time": ts, "run": run, "model": model, "dollars": round(dollars, 4), "run_summary": True,
                                "spent_today_kst": round(spent_today(), 4), "cap": cap_today()}) + "\n")
