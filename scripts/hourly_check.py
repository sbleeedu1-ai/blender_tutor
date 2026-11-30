"""The hourly check's decision, from files and numbers, so the scheduled check does not judge "is work going on"
from a thread's words (2026-11-27/28: 6 idle hours at night, a score thread resting with "Sunday" while $1.18 of
the day's cap was left, a stale goal_gap.txt read as current). Reviewed 11-28 by two outside AIs
(/mnt/project-files/v2/ops/reviews/): the score thread is found first, its state handled before any nudge, its
progress judged only from runs on its own branch, and a nudge or a notice counts only after it was delivered.

The copy in /mnt/project-files/v2/ops/ is written by `scripts/goal_gap.py --share` (bench.ledger runs it after
every measurement), so the coordinator, which has no repository, runs the same code. Standard library only.

Hourly (one --thread per unresolved thread from list_threads: state|last_activity_at|thread_id|title, or pipe the
whole list_threads JSON with --threads -):

    python3 hourly_check.py --user-idle-min 12 --thread 'working|2026-11-28T07:16:19Z|cmsg_…|도우미 답변 점수 목표까지 올리기'

Prints KEY: value lines. TO_SCORE, TO_THREAD_n and USER_n lines start with a [key]; after sending them run
    python3 hourly_check.py --delivered key1,key2      (only the ones that really went out)
so a nudge is counted, and a notice marked as told, only once it was delivered.

Other calls (each only updates check_state.json):
    --sleep          the user said they are going to sleep: notices for the user are held, no chat line
    --awake          the user wrote again: prints the held notices (deliver them, then --delivered)
    --score-branch B the score thread's git branch, so its own runs can be told from other threads' runs
    --record-usage P a weekly usage reading (the check then runs as usual)
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent if (HERE.parent / "goals.json").exists() else None  # run from the repo's scripts/
SHARED = Path(os.environ.get("BT_SHARED_DIR", "/mnt/project-files/v2"))
OPS = SHARED / "ops"
KST = timezone(timedelta(hours=9))
SCORE_THREAD = "도우미 답변 점수 목표까지 올리기"
IDLE_HOURS = 1.5  # the score thread silent this long (or resting in done) while work remains = idle
PROGRESS_HOURS = 3.0  # talking but no run on its own branch for this long = not moving either (review #4)
NUDGES_BEFORE_USER = 3  # nudges delivered in a row with no run of its own: tell the user (and keep nudging)
TELL_REPEAT_HOURS = 6  # the same notice to the user again only after this long
STARTS_BEFORE_USER = 2  # replacement score threads started with no run in between: tell the user instead
STALL_HOURS = 2.0  # any other open thread that says "working" but has been silent this long gets asked
WAITING_MIN_HOURS = 1.0  # the thread itself already asked; the check repeats it only after this long
ASLEEP_AFTER_MIN = 180  # no --sleep was given but the user has been silent this long: treat as asleep
USAGE_ASK_HOURS = 4  # ask for a usage reading at most this often (a reader that is away is asked again later)
FUTURE_SLACK = timedelta(minutes=5)  # a record later than now + this is a wrong clock, not activity
WEEK_START = datetime(2026, 11, 27, tzinfo=KST)  # weekly usage resets Fri 00:00 KST
# Subscription pace (user 11-28): the plan drops from Max (5x) to Pro on 2026-12-01, so the Max share left this
# week is meant to be used up by Mon 11-30 night: the plan line runs straight from 0% (Fri 11-27 00:00) to 100%
# (Tue 12-01 00:00). From 12-01 (Pro, talk days 12-01/12-02) go light: at most PRO_LIGHT_PCT a day above the first
# reading after the switch, counted from that reading's time, until the Fri 12-04 reset; then PRO_WEEK_PCT a day.
MAX_UNTIL = datetime(2026, 12, 1, tzinfo=KST)
PRO_RESET = datetime(2026, 12, 4, tzinfo=KST)
PRO_LIGHT_PCT = 5
PRO_WEEK_PCT = 100 / 7
PACE_SLACK = 3  # percentage points over the line still count as on pace (a reading is a rounded snapshot)
STUCK_TRIES = 3  # hypotheses measured (distinct --expect) since the goal number last rose or the last outside ask or answer
REQUESTS = SHARED.parent / "policy" / "requests"  # outside-AI requests; a breakthrough ask has "breakthrough" in its name
STATE_PRIORITY = {"working": 0, "blocked": 1, "review_ready": 2, "done": 3, "failed": 4, "stopped": 5}
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _ts(s) -> datetime | None:
    """Any ISO time (Z, +0000, +09:00, fractions of a second) as an aware datetime; None if it is not one."""
    if not isinstance(s, str) or not s.strip():
        return None
    try:
        t = datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else None


def _iso(t: datetime) -> str:
    return f"{t.astimezone(timezone.utc):%Y-%m-%dT%H:%M:%SZ}"


def _utc(t: datetime) -> str:
    return f"{t.astimezone(timezone.utc):%m-%d %H:%M} UTC"


def _hours(now: datetime, t: datetime | None) -> float | None:
    return None if t is None else (now - t).total_seconds() / 3600


def _jsonl(path: Path) -> tuple[list[dict], int]:
    """Rows, and how many lines were broken. A broken last line is a writer still writing and is not counted."""
    if not path.exists():
        return [], 0
    out, bad = [], 0
    lines = path.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except ValueError:
            bad += i < len(lines) - 1
    return out, bad


def ledger_rows() -> list[dict]:
    """All branches' runs (shared mirror) plus this checkout's, each run once."""
    rows, seen = [], set()
    for p in [OPS / "ledger_all.jsonl"] + ([REPO / "bench" / "ledger.jsonl"] if REPO else []):
        for r in _jsonl(p)[0]:
            key = (r.get("run"), r.get("ts"))
            if key not in seen:
                seen.add(key)
                rows.append(r)
    return rows


def goals() -> dict:
    p = REPO / "goals.json" if REPO else HERE / "goals.json"
    return json.loads(p.read_text(encoding="utf-8"))


def caps() -> dict | None:
    if REPO:
        return _load("goal_gap").read_caps(REPO / "bench" / "budget.py")
    p = HERE / "caps.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def cap(day: str) -> float | None:
    try:
        c = caps()
        return None if c is None else c["days"].get(day, c["default"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def user_values(goals_: dict, caps_: dict | None) -> dict:
    """The numbers only the user sets (AGENTS.md): goal targets and the daily caps."""
    return {"목표": {g["id"]: g["target"] for g in goals_.get("goals", [])},
            "하루 상한": {"기본": caps_["default"], **caps_["days"]} if caps_ else {}}


def values_changed(seen: dict | None, now: dict) -> list[str]:
    """What differs from the values the user was last told about. Nothing can stop a thread with write access
    from changing these files, so instead of a lock the user is told, once, after the fact (11-28 outside review:
    a human-only merge would undo the self-maintenance the user asked for). The first look only remembers."""
    if seen is None:
        return []
    out = []
    for kind, new in now.items():
        old = seen.get(kind, {})
        out += [f"{kind} {k}: {old.get(k, '없음')} → {new.get(k, '없음')}"
                for k in sorted(old.keys() | new.keys()) if old.get(k) != new.get(k)]
    return out


def spend(now: datetime) -> float | None:
    """Today's (KST) Anthropic dollars from the per-call log. None (= unknown, hold paid runs) when the log is
    missing, empty, or has a broken line in the middle: reading those as $0 made money look left (review #5)."""
    log = Path(os.environ.get("BT_SPEND_LOG") or SHARED / "api_spend.jsonl")
    rows, bad = _jsonl(log)
    if not rows or bad:
        return None
    day, total, earlier = now.astimezone(KST).date(), 0.0, set()
    # the Mac's copied log (api_spend_mac.jsonl) too: one balance, two machines (11-30 the Mac's $0.23 was missed)
    for path in [log, *sorted(p for p in log.parent.glob(f"{log.stem}_*{log.suffix}") if p != log)]:
        if path != log:
            rows, bad = _jsonl(path)
            if bad:
                return None
        here = set()
        for r in rows:
            t = _ts(r.get("time"))
            if t is None or r.get("run_summary") or r.get("provider", "anthropic") != "anthropic":
                continue  # same rule as engine.spend.spent: summaries repeat per-call rows
            key = (r.get("time"), r.get("model"), r.get("dollars"), r.get("source"))
            here.add(key)
            if key not in earlier and t.astimezone(KST).date() == day:
                total += r.get("dollars") or 0
        earlier |= here
    return total


def score_runs(rows: list[dict], branch: str | None, now: datetime) -> list[datetime]:
    """Times of the runs made on the score thread's own branch (bench.ledger writes the branch), so another
    thread's run cannot hide a stopped score thread (review #1). Future times are a wrong clock and left out."""
    if not branch:
        return []
    ts = [_ts(r.get("ts")) for r in rows if r.get("branch") == branch]
    return sorted(t for t in ts if t and t <= now + FUTURE_SLACK)


def stuck_line(rows: list[dict], goals_: dict, now: datetime, requests: Path | None = None) -> str | None:
    """Tries that did not move the first goal: ask outside AIs for a breakthrough before being told (11-29 user:
    "이럴때 너가 미리미리 나한테 요청을 하는거였는데"). Counts the distinct --expect hypotheses measured after the goal's
    product number last rose, or after the latest breakthrough request file, whichever is later."""
    gg = _load("goal_gap")
    goal = next((g for g in goals_["goals"] if not g.get("wish") and not g.get("lower_is_better")), None)
    runs = sorted(gg._measured(rows, goal, proxy=False), key=gg._ts) if goal else []
    if not runs:
        return None
    best, rose = None, None
    for r in runs:
        v = gg._value(r, goal["metric"])
        if best is None or v > best:
            best, rose = v, gg._ts(r)
    # an ask, or its answer (*_답.md): the tries after an answer are tests of its ideas, not a new dead end
    # (11-29: a second ask came 1 h after the answer, counting the checks of that answer's own suggestions)
    asked = [datetime.fromtimestamp(f.stat().st_mtime, timezone.utc)
             for f in (requests or REQUESTS).glob("*breakthrough*.md")]
    since = max([rose] + asked)
    tries = {}
    for r in rows:
        t, expect = _ts(r.get("ts")), (r.get("args") or {}).get("expect")
        if expect and t and since < t <= now + FUTURE_SLACK:
            tries.setdefault(expect, r.get("label"))
    if len(tries) < STUCK_TRIES:
        return None
    return (f"고침 시도 {len(tries)}개({', '.join(list(tries.values())[:6])})가 {goal['id']} {best}을 못 올림 → "
            f"외부 AI(Astra·Neon) 돌파구 요청을 지금 사용자에게 부탁할 때(external_ai_criteria.md '막혔을 때'). "
            f"요청문은 {REQUESTS}/<날짜>_..._breakthrough.md에 두면 이 알림이 다시 셈을 시작함")


def pick_score_thread(sessions: list[dict], known_id: str | None) -> tuple[dict | None, int]:
    """The score thread among the open ones: the one the check already knows, else the busiest state, then the
    latest (review #2: with two of the same title the list order used to decide). Returns it and how many."""
    found = [t for t in sessions if t.get("title") == SCORE_THREAD and not t.get("resolved")]
    for t in found:
        if known_id and t.get("thread_id") == known_id:
            return t, len(found)
    found.sort(key=lambda t: (STATE_PRIORITY.get(t.get("state"), 9),
                              -(_ts(t.get("last_activity_at")) or _EPOCH).timestamp()))
    return (found[0] if found else None), len(found)


def _week_start(now: datetime) -> datetime:
    week = WEEK_START
    while week + timedelta(days=7) <= now.astimezone(KST):
        week += timedelta(days=7)
    return week


def period_start(now: datetime) -> datetime:
    """Readings before this belong to another week or to Max and are not compared with now (review #11)."""
    week = _week_start(now)
    return max(week, MAX_UNTIL) if MAX_UNTIL <= now < PRO_RESET else week


def readings(usage: list[dict], now: datetime) -> list[tuple[datetime, float]]:
    """This period's usage readings, oldest first, by real time (not by text: Z and +09:00 mix, review #14)."""
    start, out = period_start(now), []
    for u in usage:
        t, p = _ts(u.get("time")), u.get("weekly_pct")
        if t and isinstance(p, (int, float)) and start <= t <= now + FUTURE_SLACK:
            out.append((t, float(p)))
    return sorted(out)


def plan_pct(now: datetime, pro_base: tuple[datetime, float] | None) -> float | None:
    """Where weekly usage % should be by now. None while on Pro with no reading after the switch yet."""
    now = now.astimezone(KST)
    if now < MAX_UNTIL:
        return 100 * (now - WEEK_START).total_seconds() / (MAX_UNTIL - WEEK_START).total_seconds()
    if now < PRO_RESET:
        if pro_base is None:
            return None
        t, pct = pro_base
        return pct + PRO_LIGHT_PCT * max((now - t).total_seconds(), 0) / 86400  # from the reading, not 12-01
    return PRO_WEEK_PCT * (now - _week_start(now)).total_seconds() / 86400


def token_line(pct: float | None, now: datetime, pro_base: tuple[datetime, float] | None = None) -> str:
    """Rule 8: never rest on "tokens are used up" without the real %. Unknown means keep going."""
    if pct is None:
        return "모름 → 쉬지 말고 계속(규칙 8). 사용량을 읽으면 --record-usage로 남기기"
    if pct >= 100:
        return f"주간 {pct:.0f}% → 이번 주 몫을 다 씀(구독 일꾼은 못 돎). 사용자에게 알리기"
    plan = plan_pct(now, pro_base)
    if plan is None:
        return f"주간 {pct:.0f}% · Pro로 바뀐 뒤 첫 숫자라 이것을 기준으로 삼음 → 가볍게(하루 {PRO_LIGHT_PCT}%)"
    phase = "Max 남은 몫은 월요일 밤까지 다 씀" if now < MAX_UNTIL else "Pro·발표일: 가볍게" if now < PRO_RESET else "Pro 주"
    if pct <= plan + PACE_SLACK:
        return f"주간 {pct:.0f}% / 지금까지 계획 {plan:.0f}% ({phase}) → 여유, 계속(남는 몫은 써도 됨)"
    return (f"주간 {pct:.0f}% / 지금까지 계획 {plan:.0f}% ({phase}) → 계획보다 빠름: 무료·가벼운 일은 계속, "
            "큰 일꾼 병렬만 줄이기")


def usage_due(rows: list[dict], read: list[tuple[datetime, float]], now: datetime,
              last_ask: datetime | None = None) -> str | None:
    """Read the weekly usage % after big work, not on a clock (user 11-28): any run since the last reading (proxy
    runs too: they are what spends the subscription), or no reading yet this period. Asked at most every
    USAGE_ASK_HOURS, so a reader that is away at night is not asked every hour. Returns why, or None."""
    if last_ask and _hours(now, last_ask) < USAGE_ASK_HOURS:
        return None
    if not read:
        return "Pro로 바뀐 뒤 읽은 숫자 없음" if MAX_UNTIL <= now < PRO_RESET else "이번 주 읽은 숫자 없음"
    last = read[-1][0]
    runs = [t for t in (_ts(r.get("ts")) for r in rows) if t and last < t <= now + FUTURE_SLACK]
    return f"마지막으로 읽은 뒤 측정 {len(runs)}판" if runs else None


def watch_threads(sessions: list[dict], now: datetime, score_id: str | None = None
                  ) -> tuple[list[tuple[str, str, str]], list[tuple[str, str]]]:
    """Every other open thread: 'working' but silent for STALL_HOURS is asked what it is doing; 'blocked' is
    waiting on the user and 'failed'/'stopped' died (review #12): both are for the user. Returns
    (key, thread_id, text) to send to threads and (key, text) for the user; repeats are held back by `told`."""
    to_threads, to_user = [], []
    for t in sessions:
        last = _ts(t.get("last_activity_at"))
        tid, title, st = t.get("thread_id", "?"), t.get("title", "?"), t.get("state")
        if t.get("resolved") or last is None or (score_id and tid == score_id) or title == SCORE_THREAD:
            continue
        age = _hours(now, last)
        if st == "working" and age >= STALL_HOURS:
            to_threads.append((f"nudge:{tid}", tid, f"{title} · {age:.1f}시간 조용함 → 보낼 말: \"지금 무엇을 하고 "
                               "있고 다음 할 일은 무엇인지 한 줄로 알려 주고 이어 가 주세요. 막혔으면 무엇에 막혔는지요.\""))
        elif st == "blocked" and age >= WAITING_MIN_HOURS:
            to_user.append((f"wait:{tid}", f"{title} · 사용자 답을 {age:.1f}시간째 기다림"))
        elif st in ("failed", "stopped"):
            to_user.append((f"dead:{tid}", f"{title} · {st}로 멈춤(다시 시작할지 정하기)"))
    return to_threads, to_user


def retro_line(path: Path | None = None) -> str | None:
    """A retro every N merges into main: scripts/retro_due.py counts, `goal_gap.py --share` writes the count here.
    None while it is not due (or nobody wrote a count yet: CI's review job counts again on every PR)."""
    try:
        r = json.loads((path or OPS / "retro.json").read_text(encoding="utf-8"))
        if r["since"] < r["every"]:
            return None
        late = r["since"] >= r.get("late", r["every"] + 5)
        return (f"마지막 되돌아보기({r.get('last', '?')}) 뒤 main 병합 {r['since']}번({r.get('time', '?')}에 셈) → "
                "되돌아보기를 하는 스레드가 없으면 하나 시작: 지시에 저장소 AGENTS.md '되돌아보기'와 "
                "`python3 scripts/retro_due.py`를 넣는다"
                + (". 많이 밀렸으니 사용자에게도 한 줄" if late else ""))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def decide(*, report: dict, listed: bool, thread: dict | None, runs: list[datetime], branch_since: datetime | None,
           spent: float | None, cap_today: float | None, state: dict, now: datetime) -> dict:
    """ACTION for the score work. Order (review #2/#3): no list → read it again; no score thread or a failed one
    → start one; blocked → tell the user, never nudge; then progress from runs on its own branch (review #1/#4).
    Returns the lines, plus "_score" (key, text) to send to the score thread and "_user" [(key, text)]."""
    left = None if spent is None or cap_today is None else round(cap_today - spent, 2)
    money = (f"오늘(KST) 지출 ${spent:.2f} / 상한 ${cap_today:.2f}, 남은 ${left:.2f}" if left is not None
             else "오늘 지출이나 상한을 모름(지출 기록이 없거나 깨짐) → 유료 실측은 확인될 때까지 보류")
    b = report.get("biggest")
    status = report["status"] + (f" · 가장 큰 차이 {b['id']} ({b['current']} / {b['target']})" if b else "")
    last = _ts(thread.get("last_activity_at")) if thread else None
    last = last if last and last <= now + FUTURE_SLACK else None
    act_h = _hours(now, last)
    branch = state.get("score_branch")
    prog_h = _hours(now, max([t for t in (runs[-1] if runs else None, branch_since) if t], default=None))
    nudges = state.get("nudges", 0)
    out = {"STATUS": status, "MONEY": money,
           "SCORE_THREAD": (f"{thread.get('state')} · {thread.get('thread_id')} · 마지막 활동 "
                            f"{_utc(last) if last else '모름'}") if thread else ("없음" if listed else "목록 안 받음"),
           "SCORE_RUN": ((f"자기 브랜치 마지막 측정 {_utc(runs[-1])}" if runs else "자기 브랜치 측정 없음") if branch
                         else "브랜치를 모름(점수 스레드가 --score-branch로 알려야 함)"),
           "IDLE_HOURS": "모름" if act_h is None else f"{act_h:.1f}", "_user": []}
    free = ("돈 드는 실측은 하지 말고 " if left is None or left <= 0 else
            f"남은 ${left:.2f}로 결과를 앞당길 수 있으면 쓰고, 나머지는 ")
    register = ("먼저 한 번: python3 /mnt/project-files/v2/ops/hourly_check.py --score-branch "
                "\"$(git branch --show-current)\"")

    if report["status"] == "ALL_MET":
        mark = _iso(runs[-1]) if runs else "none"
        if state.get("confirm_sent_for") == mark:
            out["ACTION"] = "NONE"
            out["SAY"] = "목표 달성 확인을 이미 부탁함. 그 뒤 점수 스레드의 새 측정이 없음."
        else:
            out["ACTION"] = "CONFIRM_DONE"
            out["_score"] = (f"done:{mark}", "숫자상 목표 달성. main에서 `python3 scripts/goal_gap.py`로 다시 "
                                             "확인하고, ALL_MET이면 BACKLOG.md 다음 단계로.")
    elif not listed:
        out["ACTION"] = "LIST_AGAIN"
        out["SAY"] = "스레드 목록 없이 돌림. list_threads를 다시 읽고 --thread를 넣어 한 번 더 돌린다."
    elif thread is None or thread.get("state") in ("failed", "stopped"):
        why = "열린 목록에 없음" if thread is None else f"{thread.get('state')}로 멈춤"
        if state.get("starts", 0) >= STARTS_BEFORE_USER:
            out["ACTION"] = "TELL_USER"
            out["_user"].append(("user:score", f"점수 스레드가 {why}. {state['starts']}번 새로 시작했는데 자기 측정이 "
                                               "한 번도 없음. 마지막 스레드의 마지막 글을 읽고 무엇이 막는지 한 줄."))
        else:
            out["ACTION"] = "START_THREAD"
            out["SAY"] = (f"점수 스레드가 {why}. 새 스레드 제목은 정확히 '{SCORE_THREAD}'. 지시에 "
                          "/mnt/project-files/DOCS.md, `python3 /mnt/project-files/v2/ops/goal_gap.py` 출력"
                          f"(goal_gap.txt는 묵었을 수 있음), \"{register}\"를 넣는다.")
            out["_score"] = ("start", out["SAY"])
    elif thread.get("state") == "blocked":
        out["ACTION"] = "WAIT_USER"
        out["SAY"] = "점수 스레드가 사용자 답을 기다림. 깨우지 않는다."
        out["_user"].append((f"wait:{thread.get('thread_id')}",
                             f"점수 스레드가 사용자 답을 기다림({act_h or 0:.1f}시간째): 그 스레드의 마지막 질문을 한 줄로."))
    elif (thread.get("state") == "working" and act_h is not None and act_h < IDLE_HOURS
          and (not branch or (prog_h is not None and prog_h < PROGRESS_HOURS))):
        out["ACTION"] = "NONE"
        out["SAY"] = f"점수 스레드가 {act_h * 60:.0f}분 전에 움직임."
    else:
        why = (f"{act_h:.1f}시간 조용함" if act_h is not None and act_h >= IDLE_HOURS
               else "활동 시각 모름" if act_h is None
               else f"{thread.get('state')}로 쉬는 중" if thread.get("state") != "working"
               else f"말은 하지만 자기 측정이 {'없음' if prog_h is None else f'{prog_h:.1f}시간째 없음'}")
        out["ACTION"] = "NUDGE_SCORE_THREAD"
        out["_score"] = ("score", f"goal_gap이 {status}예요({why}). {free}돈 안 드는 일(대리 측정, 코드, 실패 원인 "
                                  f"찾기)로 지금 이어 가 주세요. 다음: {b['next'] if b else ''} 미루기는 사용자가 말했을 "
                                  "때만 돼요." + ("" if branch else f" {register}"))
        if nudges >= NUDGES_BEFORE_USER:
            out["ACTION"] = "NUDGE_AND_TELL_USER"  # keep nudging: a stall that clears by itself is picked up
            out["_user"].append(("user:score", f"점수 스레드를 {nudges}번 깨웠는데 자기 측정이 없음({why}). 그 스레드 "
                                               "마지막 글을 읽고 무엇에 막혔는지 한 줄."))
    return out


def apply_delivered(state: dict, keys: list[str], now: datetime) -> dict:
    """Count what really went out (review #7): a nudge only after message_thread succeeded, a notice only after
    the user saw it."""
    s = json.loads(json.dumps(state))
    told, held = s.setdefault("told", {}), s.setdefault("held", {})
    for k in keys:
        if k == "score":
            s["nudges"] = s.get("nudges", 0) + 1
        elif k == "start":
            s["starts"] = s.get("starts", 0) + 1
            for gone in ("score_thread_id", "score_branch", "branch_since"):  # a new thread, a new branch
                s.pop(gone, None)
        elif k == "usage":
            s["last_usage_ask"] = _iso(now)
        elif k.startswith("done:"):
            s["confirm_sent_for"] = k[5:]
        elif k.startswith("retro:"):
            s["retro_sent_for"] = k[6:]
        elif k == "values":
            if "values_pending" in s:
                s["user_values"] = s.pop("values_pending")
        else:
            told[k] = _iso(now)
        held.pop(k, None)
    return s


def awake(state: dict, user_idle_min: float | None) -> bool:
    """The user's rule (11-28): a check line while they are up, nothing while they sleep. They say when they go to
    sleep (--sleep) and their next message clears it (--awake); if they forgot, ASLEEP_AFTER_MIN of silence."""
    if state.get("asleep_since"):
        return False
    return user_idle_min is not None and user_idle_min <= ASLEEP_AFTER_MIN


def version() -> str:
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:8]


def load_state() -> dict:
    try:
        s = json.loads((OPS / "check_state.json").read_text(encoding="utf-8"))
        return s if isinstance(s, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(state: dict) -> None:
    if not OPS.is_dir():
        return
    tmp = OPS / f".check_state.{os.getpid()}.tmp"
    tmp.write_text(json.dumps(state, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, OPS / "check_state.json")  # a cut-off write never leaves half a file (review #13)


def _sessions(threads: str | None, specs: list[str]) -> list[dict]:
    sessions = []
    if threads == "-":
        data = json.loads(sys.stdin.read() or "{}")
        sessions = list(data.get("sessions", []) if isinstance(data, dict) else data)
    for spec in specs:
        st, last, tid, title = (spec.split("|", 3) + ["", "", "", ""])[:4]
        sessions.append({"state": st.strip(), "last_activity_at": last.strip(), "thread_id": tid.strip(),
                         "title": title.strip()})
    return sessions


def check(*, sessions: list[dict], listed: bool, user_idle_min: float | None, weekly_pct: float | None,
          state: dict, now: datetime) -> tuple[dict, dict]:
    """One hourly check: the lines to print and the state to keep."""
    s = json.loads(json.dumps(state))
    thread, dupes = pick_score_thread(sessions, s.get("score_thread_id"))
    if thread and thread.get("thread_id") and thread.get("thread_id") != s.get("score_thread_id"):
        if s.get("score_thread_id"):
            s.pop("score_branch", None)  # another thread took the score work over
            s.pop("branch_since", None)
        s["score_thread_id"] = thread["thread_id"]
    rows = ledger_rows()
    runs = score_runs(rows, s.get("score_branch"), now)
    if runs and _iso(runs[-1]) != s.get("progress_seen"):
        s.update(progress_seen=_iso(runs[-1]), nudges=0, starts=0)  # only its own run resets them (review #4)
    report = _load("goal_gap").gaps(goals(), rows, now)
    out = decide(report=report, listed=listed, thread=thread, runs=runs, branch_since=_ts(s.get("branch_since")),
                 spent=spend(now), cap_today=cap(now.astimezone(KST).date().isoformat()), state=s, now=now)
    if not s.get("score_branch") and out["ACTION"] == "NONE":
        s["nudges"] = 0  # branch not known yet: its activity is all there is to go on
    user, score = out.pop("_user"), out.pop("_score", None)
    if dupes > 1:
        out["SCORE_THREAD"] += f" (같은 제목 {dupes}개: 이것을 봄)"
    if score:
        to = "새 스레드" if score[0] == "start" else thread.get("thread_id")
        out["TO_SCORE"] = f"[{score[0]}] {to} · 보낼 말: \"{score[1]}\""

    read = readings(usage_rows(), now)
    if weekly_pct is not None:
        read.append((now, weekly_pct))
    base = next((r for r in read if r[0] >= MAX_UNTIL), None) if now >= MAX_UNTIL else None
    out["TOKENS"] = token_line(read[-1][1] if read else None, now, base) + (
        f" (읽은 때 {_utc(read[-1][0])})" if read else "")
    to_threads, to_user = watch_threads(sessions, now, s.get("score_thread_id"))
    due = usage_due(rows, read, now, _ts(s.get("last_usage_ask")))
    if due:
        to_threads.append(("usage", "브라우저", f"{due} → 앱 내장 브라우저를 쓸 수 있는 스레드 하나(되도록 바쁘지 않은 "
                           "것)에 부탁: claude.ai/settings/usage를 읽고 `python3 /mnt/project-files/v2/ops/hourly_check.py "
                           "--record-usage <이번 주 %> --session-pct <현재 세션 %> --note \"<페이지 경고 문구>\"`. 그런 "
                           "스레드가 없고 사용자가 깨어 있으면 사용량 화면 스크린숏을 부탁해도 됨. 둘 다 안 되면 넘어감(모름=계속)"))
    retro = retro_line()
    if retro:
        out["RETRO"] = retro
        since = retro.split("병합 ", 1)[1].split("번", 1)[0]
        if s.get("retro_sent_for") != since:
            to_threads.append((f"retro:{since}", "새 스레드", retro))
        if "사용자에게도" in retro:
            user.append(("retro", retro))
    values = user_values(goals(), caps())
    if s.get("user_values") is None:
        s["user_values"] = values  # the first look only remembers
    changed = values_changed(s.get("user_values"), values)
    if changed:
        s["values_pending"] = values
        out["USER_VALUES"] = "; ".join(changed)
        user.append(("values", "사용자가 정하는 값이 바뀜: " + "; ".join(changed) + ". 사용자가 시킨 것인지 확인"))
    stuck = stuck_line(rows, goals(), now)
    if stuck:
        out["STUCK"] = stuck
        user.append(("stuck", stuck))
    for i, (key, tid, text) in enumerate(to_threads):
        out[f"TO_THREAD_{i + 1}"] = f"[{key}] {tid} · {text}"
    out["OTHER_THREADS"] = f"열린 스레드 {sum(not t.get('resolved') for t in sessions)}개 봄" if listed else "목록 안 받음"

    told, held = s.get("told", {}), dict(s.get("held", {}))
    for key, text in user + to_user:  # a notice already told within TELL_REPEAT_HOURS is not repeated
        seen = _ts(told.get(key))
        if key == "values" or seen is None or _hours(now, seen) >= TELL_REPEAT_HOURS:
            held[key] = text
    if awake(s, user_idle_min):
        for i, (key, text) in enumerate(held.items()):
            out[f"USER_{i + 1}"] = f"[{key}] {text}"
        held = {}  # shown now; one that did not reach the user comes back next hour (told was not set)
        out["CHAT"] = (f"점검: {out['STATUS']} · {out['ACTION']} · 점수 스레드 조용 {out['IDLE_HOURS']}h · {out['MONEY']}"
                       + (" · 되돌아보기 할 때" if retro else ""))
    else:
        out["CHAT"] = "-"
        if held:
            out["HELD"] = f"사용자에게 알릴 것 {len(held)}건 보관(사용자가 다시 쓰면 --awake로 꺼냄)"
    s["held"] = held
    keys = [v[1:v.index("]")] for k, v in out.items() if k.startswith("TO_") or k.split("_")[-1].isdigit()]
    if keys:
        out["AFTER_SEND"] = f"python3 {OPS / 'hourly_check.py'} --delivered {','.join(keys)}  (실제로 보낸 것만)"
    out["VERSION"] = version()
    out["CHAT"] = out.pop("CHAT")  # keep CHAT last
    s.update(last_check=_iso(now), last_action=out["ACTION"], version=out["VERSION"], errors=0, last_ok=_iso(now))
    return out, s


def usage_rows() -> list[dict]:
    return _jsonl(OPS / "usage.jsonl")[0]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--user-idle-min", type=float, help="minutes since the user last wrote (from the wake)")
    ap.add_argument("--threads", help="'-' to read the list_threads result (JSON) from stdin")
    ap.add_argument("--thread", action="append", default=[], help="state|last_activity_at|thread_id|title, repeatable")
    ap.add_argument("--weekly-pct", type=float, help="weekly subscription usage %% if someone read it just now")
    ap.add_argument("--record-usage", type=float, help="write a reading: weekly %% from claude.ai/settings/usage")
    ap.add_argument("--session-pct", type=float, help="with --record-usage: the current 5-hour session %%")
    ap.add_argument("--note", default="", help="with --record-usage: the page's own pace warning, if any")
    ap.add_argument("--delivered", help="comma-separated [keys] of what really went out after the last check")
    ap.add_argument("--sleep", action="store_true", help="the user said they are going to sleep")
    ap.add_argument("--awake", action="store_true", help="the user wrote again: print the held notices")
    ap.add_argument("--score-branch", help="the score thread's git branch")
    ap.add_argument("--now", help="ISO time, for tests (nothing is written)")
    a = ap.parse_args(argv)
    now = _ts(a.now) if a.now else datetime.now(timezone.utc)
    write = not a.now
    state = load_state()
    if a.delivered is not None or a.sleep or a.awake or a.score_branch:
        if a.delivered:
            state = apply_delivered(state, [k.strip() for k in a.delivered.split(",") if k.strip()], now)
            print(f"delivered: {a.delivered}")
        if a.sleep:
            state["asleep_since"] = _iso(now)
            print("asleep: 사용자 알림은 보관, 채팅 줄 없음")
        if a.score_branch:
            state.update(score_branch=a.score_branch.strip(), branch_since=_iso(now))
            print(f"score branch: {a.score_branch.strip()}")
        if a.awake:
            state.pop("asleep_since", None)
            held = state.get("held", {})
            for i, (key, text) in enumerate(held.items()):
                print(f"USER_{i + 1}: [{key}] {text}")
            if held:
                print(f"AFTER_SEND: python3 {OPS / 'hourly_check.py'} --delivered {','.join(held)}  (실제로 보낸 것만)")
            state["held"] = {}
            print(f"awake: 보관했던 알림 {len(held)}건")
        if write:
            save_state(state)
        return 0
    if a.record_usage is not None and write:  # then the check runs as usual (review #13)
        OPS.mkdir(parents=True, exist_ok=True)
        with (OPS / "usage.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"time": _iso(now), "weekly_pct": a.record_usage, "session_pct": a.session_pct,
                                "note": a.note}, ensure_ascii=False) + "\n")
        print(f"RECORDED: 주간 {a.record_usage}% ({_utc(now)})")
    weekly = a.weekly_pct if a.weekly_pct is not None else (a.record_usage if not write else None)
    try:
        sessions = _sessions(a.threads, a.thread)
        out, state = check(sessions=sessions, listed=bool(sessions) or a.threads == "-",
                           user_idle_min=a.user_idle_min, weekly_pct=weekly, state=state, now=now)
    except Exception as e:  # noqa: BLE001 — a broken check must say so, not fall silent (review #14)
        state["errors"] = state.get("errors", 0) + 1
        print("ACTION: SCRIPT_ERROR")
        print(f"ERROR: {type(e).__name__}: {e} (연속 {state['errors']}번, 마지막 성공 {state.get('last_ok', '모름')})")
        print(f"VERSION: {version()}")
        if write:
            save_state(state)
        return 1
    text = "\n".join(f"{k}: {v}" for k, v in out.items())
    print(text)
    if write and OPS.is_dir():
        save_state(state)
        (OPS / "last_check.txt").write_text(f"{now:%Y-%m-%d %H:%M} UTC\n{text}\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
