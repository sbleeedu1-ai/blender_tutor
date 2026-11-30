"""scripts/hourly_check.py: an idle score thread is caught even while other threads run, a deferral is not rest,
and nothing is posted while the user is away (2026-11-28 user: the hourly check kept going off course). The
tests marked "review #n" reproduce what the 11-28 outside reviews (Astra, Neon; /mnt/project-files/v2/ops/reviews/)
found broken before the fix."""

import importlib.util
import io
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("hourly_check", ROOT / "scripts" / "hourly_check.py")
hc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hc)

NOW = datetime(2026, 11, 28, 6, 23, tzinfo=timezone.utc)
REMAINS = {"status": "WORK_REMAINS", "biggest": {"id": "b", "current": 17, "target": 40, "next": "고칠 것"}}


def at(h, m=0, d=28):
    return datetime(2026, 11, d, h, m, tzinfo=timezone.utc)


def score(state, last):
    return {"thread_id": "s", "title": hc.SCORE_THREAD, "state": state, "last_activity_at": hc._iso(last)}


def run(**kw):
    base = dict(report=REMAINS, listed=True, thread=None, runs=[], branch_since=None, spent=1.12, cap_today=2.3,
                state={}, now=NOW)
    return hc.decide(**(base | kw))


@pytest.fixture
def ops(tmp_path, monkeypatch):
    d = tmp_path / "ops"
    d.mkdir()
    monkeypatch.setattr(hc, "OPS", d)
    log = tmp_path / "spend.jsonl"
    log.write_text(json.dumps({"time": "2026-11-28T05:00:00Z", "dollars": 1.0}) + "\n", encoding="utf-8")
    monkeypatch.setenv("BT_SPEND_LOG", str(log))
    return d


def test_recently_active_working_score_thread_is_left_alone():
    assert run(thread=score("working", at(6, 10)))["ACTION"] == "NONE"


def test_deferred_score_thread_is_nudged_with_money_left():
    # 11-28: the score thread said "Sunday" and rested with $1.18 of the day's cap left
    out = run(thread=score("done", at(3, 10)))
    assert out["ACTION"] == "NUDGE_SCORE_THREAD"
    assert out["_score"][0] == "score" and "$1.18" in out["_score"][1] and "미루기는 사용자가 말했을 때만" in out["_score"][1]


def test_no_money_left_or_unknown_money_still_means_free_work_not_rest():
    assert "돈 드는 실측은 하지 말고" in run(spent=2.4, thread=score("done", at(1)))["_score"][1]
    out = run(spent=None, thread=score("done", at(1)))
    assert "돈 드는 실측은 하지 말고" in out["_score"][1] and "보류" in out["MONEY"]


def test_other_work_does_not_hide_a_stopped_score_thread():
    # review #1: another thread's run at 07:59 used to make an 8-hour-silent score thread look busy
    assert run(thread=score("working", at(0)), now=at(8))["ACTION"] == "NUDGE_SCORE_THREAD"


def test_talking_without_its_own_runs_is_not_progress():
    # review #4 / Neon #2: once its branch is known, a one-line reply does not count as moving
    st = {"score_branch": "claude/x"}
    out = run(thread=score("working", at(6, 10)), runs=[at(1)], state=st)
    assert out["ACTION"] == "NUDGE_SCORE_THREAD" and "자기 측정이" in out["_score"][1]
    assert run(thread=score("working", at(6, 10)), runs=[at(5)], state=st)["ACTION"] == "NONE"
    assert run(thread=score("working", at(6, 10)), branch_since=at(5), state=st)["ACTION"] == "NONE"


def test_score_runs_are_only_its_own_branch_and_not_from_the_future():
    rows = [{"ts": "2026-11-28T05:00:00+0000", "branch": "claude/s"},
            {"ts": "2026-11-28T06:00:00+0000", "branch": "claude/other"},
            {"ts": "2026-11-29T06:00:00+0000", "branch": "claude/s"}]  # review #10: a wrong clock
    assert hc.score_runs(rows, "claude/s", NOW) == [at(5)]
    assert hc.score_runs(rows, None, NOW) == []


def test_missing_or_failed_score_thread_starts_one_and_repeated_starts_reach_the_user():
    # review #2 / Neon #3: no score thread used to give NONE or a nudge to nobody
    out = run(thread=None)
    assert out["ACTION"] == "START_THREAD" and out["_score"][0] == "start" and hc.SCORE_THREAD in out["SAY"]
    assert run(thread=score("failed", at(1)))["ACTION"] == "START_THREAD"
    # review #3: a stopped thread at nudges=3 used to get TELL_USER before any restart
    assert run(thread=score("stopped", at(1)), state={"nudges": 3})["ACTION"] == "START_THREAD"
    out = run(thread=None, state={"starts": 2})
    assert out["ACTION"] == "TELL_USER" and out["_user"][0][0] == "user:score"
    assert run(listed=False)["ACTION"] == "LIST_AGAIN"


def test_blocked_score_thread_is_never_nudged():
    # review #3 / Neon #5: a score thread waiting for the user's answer used to be told not to defer
    out = run(thread=score("blocked", at(6, 22)))
    assert out["ACTION"] == "WAIT_USER" and "_score" not in out and out["_user"][0][0] == "wait:s"


def test_duplicate_titles_pick_the_known_one_then_the_busiest():
    a = score("failed", at(6)) | {"thread_id": "old"}
    b = score("working", at(5)) | {"thread_id": "new"}
    for order in ([a, b], [b, a]):  # review #2: the list order used to decide
        assert hc.pick_score_thread(order, None) == (b, 2)
    assert hc.pick_score_thread([a, b], "old")[0] is a
    assert hc.pick_score_thread([], None) == (None, 0)


def test_repeated_nudges_tell_the_user_and_keep_nudging():
    out = run(thread=score("done", at(1)), state={"nudges": 3})
    assert out["ACTION"] == "NUDGE_AND_TELL_USER" and out["_score"][0] == "score" and out["_user"][0][0] == "user:score"


def test_all_met_asks_once_per_run():
    met = {"status": "ALL_MET", "biggest": None}
    out = run(report=met, runs=[at(5)])
    assert out["ACTION"] == "CONFIRM_DONE"
    sent = hc.apply_delivered({}, [out["_score"][0]], NOW)
    assert run(report=met, runs=[at(5)], state=sent)["ACTION"] == "NONE"  # Neon #9: not every hour
    assert run(report=met, runs=[at(5), at(6)], state=sent)["ACTION"] == "CONFIRM_DONE"


def test_a_nudge_counts_only_once_delivered(ops):
    # review #7: the count used to go up when the line was printed, sent or not
    s1 = score("done", at(1))
    out, st = hc.check(sessions=[s1], listed=True, user_idle_min=5, weekly_pct=None, state={}, now=NOW)
    assert out["TO_SCORE"].startswith("[score] s") and st.get("nudges", 0) == 0
    assert "--delivered score" in out["AFTER_SEND"]
    assert hc.apply_delivered(st, ["score"], NOW)["nudges"] == 1
    # the same check run twice (Neon #13) still counts nothing until one delivery
    _, st2 = hc.check(sessions=[s1], listed=True, user_idle_min=5, weekly_pct=None, state=st, now=NOW)
    assert st2.get("nudges", 0) == 0


def test_only_a_run_of_its_own_resets_the_count(ops, monkeypatch):
    monkeypatch.setattr(hc, "ledger_rows", lambda: [{"ts": "2026-11-28T06:00:00+0000", "branch": "other"}])
    st = {"nudges": 2, "score_branch": "mine", "score_thread_id": "s", "branch_since": "2026-11-28T00:00:00Z"}
    _, after = hc.check(sessions=[score("working", at(6, 20))], listed=True, user_idle_min=5, weekly_pct=None,
                        state=st, now=NOW)
    assert after["nudges"] == 2  # another branch's run and a fresh reply do not reset it
    monkeypatch.setattr(hc, "ledger_rows", lambda: [{"ts": "2026-11-28T06:00:00+0000", "branch": "mine"}])
    _, after = hc.check(sessions=[score("working", at(6, 20))], listed=True, user_idle_min=5, weekly_pct=None,
                        state=st, now=NOW)
    assert after["nudges"] == 0


def test_a_new_score_thread_forgets_the_old_branch(ops):
    st = {"score_thread_id": "old", "score_branch": "claude/old", "branch_since": "2026-11-28T00:00:00Z"}
    _, after = hc.check(sessions=[score("working", at(6, 20))], listed=True, user_idle_min=5, weekly_pct=None,
                        state=st, now=NOW)
    assert after["score_thread_id"] == "s" and "score_branch" not in after


def test_spend_log_that_is_empty_or_broken_is_unknown(tmp_path, monkeypatch):
    # review #5: an empty or cut file used to read as $0, which looks like money left
    log = tmp_path / "s.jsonl"
    monkeypatch.setenv("BT_SPEND_LOG", str(log))
    assert hc.spend(NOW) is None
    log.write_text("", encoding="utf-8")
    assert hc.spend(NOW) is None
    log.write_text('{"time": "2026-11-28T05:00:00Z", "dollars": 1.5', encoding="utf-8")
    assert hc.spend(NOW) is None
    log.write_text('{"time": "2026-11-28T05:00:00Z", "dollars": 1.0}\n{bad\n'
                   '{"time": "2026-11-28T05:10:00Z", "dollars": 0.2}\n', encoding="utf-8")
    assert hc.spend(NOW) is None  # a broken line in the middle: something was lost
    log.write_text('{"time": "2026-11-28T05:00:00Z", "dollars": 1.0}\n'
                   '{"time": "2026-11-28T05:00:01Z", "provider": "openai", "dollars": 9}\n{"time": "2026-11-2',
                   encoding="utf-8")
    assert hc.spend(NOW) == 1.0  # a half-written last line is a writer still writing


def test_spend_adds_the_macs_copied_log(tmp_path, monkeypatch):
    log = tmp_path / "s.jsonl"
    monkeypatch.setenv("BT_SPEND_LOG", str(log))
    row = '{"time": "2026-11-28T05:00:00Z", "model": "m", "dollars": 1.0}\n'
    log.write_text(row, encoding="utf-8")
    (tmp_path / "s_mac.jsonl").write_text(row + '{"time": "2026-11-28T05:01:00Z", "dollars": 0.25}\n',
                                          encoding="utf-8")
    assert hc.spend(NOW) == 1.25  # the copied cloud row counts once


def test_times_with_fractions_offsets_or_junk():
    # review #10 / Neon #6: ".123Z" used to stop the whole check with ValueError
    assert hc._ts("2026-11-28T08:24:11.123Z") == datetime(2026, 11, 28, 8, 24, 11, 123000, tzinfo=timezone.utc)
    assert hc._ts("2026-11-28T17:00:00+09:00") == at(8)
    assert hc._ts("2026-11-28T08:00:00+0000") == at(8)
    assert hc._ts("null") is None and hc._ts(None) is None and hc._ts("2026-11-28T08:00:00") is None


def test_awake_and_asleep_follow_what_the_user_said():
    # Neon #1 / Astra #9: with a 30-minute window a user writing at :10 was always "away" at the hourly check
    assert hc.awake({}, 50) and hc.awake({}, 170)
    assert not hc.awake({}, 200) and not hc.awake({}, None)  # forgot to say: 3 hours of silence
    assert not hc.awake({"asleep_since": "2026-11-28T00:00:00Z"}, 5)


def test_notices_are_held_while_asleep_and_come_out_on_awake(ops, capsys):
    blocked = {"thread_id": "b", "title": "답 기다림", "state": "blocked", "last_activity_at": "2026-11-28T04:00:00Z"}
    sessions = [score("working", at(6, 20)), blocked]
    out, st = hc.check(sessions=sessions, listed=True, user_idle_min=5, weekly_pct=None,
                       state={"asleep_since": "2026-11-28T00:00:00Z"}, now=NOW)
    assert out["CHAT"] == "-" and "wait:b" in st["held"] and not any(k.startswith("USER_") for k in out)
    hc.save_state(st)
    hc.main(["--awake"])
    printed = capsys.readouterr().out
    assert "USER_1: [wait:b]" in printed and "--delivered wait:b" in printed
    after = hc.load_state()
    assert "asleep_since" not in after and after["held"] == {}
    told = hc.apply_delivered(after, ["wait:b"], NOW)
    out, _ = hc.check(sessions=sessions, listed=True, user_idle_min=5, weekly_pct=None, state=told, now=NOW)
    assert out["CHAT"].startswith("점검: ") and not any(k.startswith("USER_") for k in out)  # said once, not hourly


def test_every_open_thread_is_watched_not_only_the_score_thread():
    sessions = [
        {"thread_id": "a", "title": "다른 일", "state": "working", "last_activity_at": "2026-11-28T03:00:00Z"},
        {"thread_id": "b", "title": "답 기다림", "state": "blocked", "last_activity_at": "2026-11-28T05:00:00Z"},
        {"thread_id": "f", "title": "방금 물음", "state": "blocked", "last_activity_at": "2026-11-28T06:00:00Z"},
        {"thread_id": "c", "title": "끝남", "state": "done", "last_activity_at": "2026-11-28T01:00:00Z"},
        {"thread_id": "d", "title": "막 움직임", "state": "working", "last_activity_at": "2026-11-28T06:00:00Z"},
        {"thread_id": "e", "title": "닫힘", "state": "working", "resolved": True, "last_activity_at": "2026-11-27T00:00:00Z"},
        {"thread_id": "g", "title": "죽음", "state": "failed", "last_activity_at": "2026-11-28T06:00:00Z"},
    ]
    to_threads, to_user = hc.watch_threads(sessions, NOW)
    assert [k for k, _, _ in to_threads] == ["nudge:a"]
    assert [k for k, _ in to_user] == ["wait:b", "dead:g"]  # Neon #12: a dead thread is said too


def test_token_rule_unknown_means_continue_and_pace_is_checked():
    assert "계속" in hc.token_line(None, NOW)
    # Sat 15:23 KST: Max share runs out by Tue 00:00, so the line is at ~41%; 42% read at 16:26 is not "too fast"
    assert "여유" in hc.token_line(42, NOW)
    assert "빠름" in hc.token_line(80, NOW)
    assert "다 씀" in hc.token_line(100, at(14, 59, d=30))  # review #11: 100% at Mon 23:59 used to read "여유"
    tue = datetime(2026, 11, 30, 18, 0, tzinfo=timezone.utc)  # Tue 12-01 03:00 KST, on Pro
    assert "기준" in hc.token_line(30, tue)  # first reading after the switch
    base = (tue, 30.0)
    assert "여유" in hc.token_line(30, tue, base) and "빠름" in hc.token_line(40, tue, base)
    # review #12: a first reading late on 12-02 is the line from then, not plus the days since 12-01
    late = (datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc), 60.0)
    assert hc.plan_pct(late[0], late) == 60.0


def test_readings_from_last_week_or_before_the_switch_are_not_used():
    usage = [{"time": "2026-11-30T14:00:00Z", "weekly_pct": 95},  # Mon 23:00 KST, still Max
             {"time": "2026-11-28T10:00:00Z", "weekly_pct": 50},
             {"time": "2026-11-28T15:00:00+09:00", "weekly_pct": 40}]  # 06:00 UTC: older than 10:00Z
    assert [p for _, p in hc.readings(usage, at(11))] == [40, 50]  # review #14: by time, not by text
    assert hc.readings(usage, datetime(2026, 11, 30, 16, 0, tzinfo=timezone.utc)) == []  # 12-01 01:00 KST
    assert hc.readings(usage, datetime(2026, 12, 3, 16, 0, tzinfo=timezone.utc)) == []  # 12-04 01:00 KST: new week


def test_usage_is_read_after_big_work_not_on_a_clock():
    run_ = {"ts": "2026-11-28T06:20:00+0000", "args": {"set": "check", "proxy": True}}
    read = [(at(6), 40.0)]
    assert hc.usage_due([run_], read, NOW)  # proxy runs spend the subscription too (Neon #7)
    assert hc.usage_due([], read, NOW) is None
    assert hc.usage_due([], [], NOW) == "이번 주 읽은 숫자 없음"
    assert hc.usage_due([], [], NOW, last_ask=at(4)) is None  # asked 2 hours ago: not every hour (Neon #9)
    assert "Pro" in hc.usage_due([], [], datetime(2026, 11, 30, 16, 0, tzinfo=timezone.utc))


def test_record_usage_then_the_check_still_runs(capsys):
    # review #13: --record-usage used to stop before the check, so that hour had no ACTION
    hc.main(["--record-usage", "44", "--now", "2026-11-28T06:23:00Z", "--user-idle-min", "5",
             "--thread", f"done|2026-11-28T02:00:00Z|s|{hc.SCORE_THREAD}"])
    out = capsys.readouterr().out
    assert "ACTION: NUDGE_SCORE_THREAD" in out and "주간 44%" in out


def test_threads_from_stdin_find_the_score_thread(monkeypatch, capsys):
    data = {"sessions": [{"thread_id": "s", "title": hc.SCORE_THREAD, "state": "done",
                          "last_activity_at": "2026-11-28T02:00:00Z"}]}
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(data)))
    hc.main(["--threads", "-", "--now", "2026-11-28T06:23:00Z", "--user-idle-min", "5"])
    out = capsys.readouterr().out
    assert "SCORE_THREAD: done · s" in out and out.strip().splitlines()[-1].startswith("CHAT: 점검: ")


def test_short_thread_arguments(capsys):
    hc.main(["--now", "2026-11-28T06:23:00Z", "--user-idle-min", "5",
             "--thread", f"done|2026-11-28T02:00:00Z|s|{hc.SCORE_THREAD}",
             "--thread", "working|2026-11-28T03:00:00Z|a|다른 일"])
    out = capsys.readouterr().out
    assert "ACTION: NUDGE_SCORE_THREAD" in out and "[nudge:a] a · 다른 일" in out and "VERSION: " in out


def test_a_broken_input_says_so_instead_of_falling_silent(monkeypatch, capsys):
    monkeypatch.setattr(hc, "ledger_rows", lambda: 1 / 0)
    assert hc.main(["--now", "2026-11-28T06:23:00Z", "--user-idle-min", "5"]) == 1
    out = capsys.readouterr().out
    assert "ACTION: SCRIPT_ERROR" in out and "ZeroDivisionError" in out  # review #14


def test_caps_come_from_budget_py():
    gg = hc._load("goal_gap")
    caps = gg.read_caps(ROOT / "bench" / "budget.py")
    import bench.budget as budget
    assert caps == {"default": budget.CAP, "days": budget.DAY_CAPS}


def test_share_writes_a_runnable_copy(tmp_path, monkeypatch):
    from bench import ledger
    ops = tmp_path / "v2" / "ops"
    (tmp_path / "v2").mkdir()
    monkeypatch.setattr(ledger.subprocess, "run", lambda *a, **k: None)
    ledger.share({"ts": "2026-11-28T06:00:00+0000", "run": "r1"}, ops)
    assert json.loads((ops / "ledger_all.jsonl").read_text(encoding="utf-8"))["run"] == "r1"
    gg = hc._load("goal_gap")
    monkeypatch.setattr(gg, "OPS", ops)
    monkeypatch.setattr(gg, "_git", lambda *a: "")  # no origin/main here: this checkout's files are copied
    gg.share_ops()
    assert {p.name for p in ops.iterdir()} >= {"goal_gap.py", "hourly_check.py", "goals.json", "caps.json"}


def test_a_due_retro_is_said_from_the_shared_count(tmp_path):
    count = tmp_path / "retro.json"
    assert hc.retro_line(count) is None  # nobody counted yet
    count.write_text(json.dumps({"since": 9, "every": 10, "grace": 3, "last": "abc1234 2026-11-28"}), encoding="utf-8")
    assert hc.retro_line(count) is None
    count.write_text(json.dumps({"since": 11, "every": 10, "grace": 3, "last": "abc1234 2026-11-28"}), encoding="utf-8")
    line = hc.retro_line(count)
    assert "병합 11번" in line and "사용자에게도" not in line
    count.write_text(json.dumps({"since": 16, "every": 10, "late": 15, "last": "abc1234 2026-11-28"}), encoding="utf-8")
    assert "사용자에게도 한 줄" in hc.retro_line(count)
    count.write_text("{half", encoding="utf-8")
    assert hc.retro_line(count) is None


def test_a_due_retro_is_asked_once_per_count(ops):
    (ops / "retro.json").write_text(json.dumps({"since": 11, "every": 10}), encoding="utf-8")
    out, st = hc.check(sessions=[score("working", at(6, 20))], listed=True, user_idle_min=5, weekly_pct=None,
                       state={}, now=NOW)
    assert any(str(v).startswith("[retro:11]") for v in out.values())
    out, _ = hc.check(sessions=[score("working", at(6, 20))], listed=True, user_idle_min=5, weekly_pct=None,
                      state=hc.apply_delivered(st, ["retro:11"], NOW), now=NOW)
    assert not any(str(v).startswith("[retro:") for v in out.values()) and "RETRO" in out


def test_a_change_to_the_users_numbers_is_said_once_it_is_seen():
    """Goal targets and daily caps are the user's to set; no lock holds against a thread with write access,
    so the check says what changed (11-28 outside review, instead of a human-only merge)."""
    goals = {"goals": [{"id": "check50_blender", "target": 40}]}
    caps = {"default": 1.0, "days": {"2026-11-28": 2.3}}
    seen = hc.user_values(goals, caps)
    assert hc.values_changed(None, seen) == []  # the first look only remembers
    assert hc.values_changed(seen, seen) == []
    now = hc.user_values({"goals": [{"id": "check50_blender", "target": 30}]},
                         {"default": 1.0, "days": {"2026-11-28": 6.3, "2026-11-29": 2.5}})
    assert hc.values_changed(seen, now) == ["목표 check50_blender: 40 → 30", "하루 상한 2026-11-28: 2.3 → 6.3",
                                            "하루 상한 2026-11-29: 없음 → 2.5"]


def test_a_changed_value_stays_a_notice_until_delivered(ops):
    old = json.loads(json.dumps(hc.user_values(hc.goals(), hc.caps())))
    old["목표"]["check50_blender"] = 35
    out, st = hc.check(sessions=[score("working", at(6, 20))], listed=True, user_idle_min=None, weekly_pct=None,
                       state={"user_values": old}, now=NOW)
    assert "USER_VALUES" in out and "values" in st["held"] and st["user_values"] == old  # asleep: held, not seen
    st = hc.apply_delivered(st, ["values"], NOW)
    out, _ = hc.check(sessions=[score("working", at(6, 20))], listed=True, user_idle_min=5, weekly_pct=None,
                      state=st, now=NOW)
    assert "USER_VALUES" not in out


def test_tries_that_do_not_raise_the_goal_ask_for_outside_help_until_a_request_is_written(tmp_path):
    """11-29 user: when fixes keep failing, ask the user for an outside-AI breakthrough request without waiting."""
    g = {"goals": [{"id": "g", "set": "check", "cases": 50, "metric": "solved", "target": 40}]}
    real = {"ts": "2026-11-28T01:00:00+0000", "cases": 50, "solved": 23, "args": {"set": "check"}}
    def tri(h, e):
        return {"ts": f"2026-11-28T0{h}:00:00+0000", "label": e, "args": {"set": "dev", "expect": e}}
    rows = [real, tri(2, "a"), tri(3, "b"), tri(3, "b")]
    assert hc.stuck_line(rows, g, NOW, tmp_path) is None  # two distinct hypotheses: not stuck yet
    rows.append(tri(4, "c"))
    assert "외부 AI" in hc.stuck_line(rows, g, NOW, tmp_path)
    rows.append({**real, "ts": "2026-11-28T05:00:00+0000", "solved": 24})  # the goal number rose: count restarts
    assert hc.stuck_line(rows, g, NOW, tmp_path) is None
    rows = rows[:-1]
    req = tmp_path / "20261128_x_breakthrough.md"
    req.write_text("요청", encoding="utf-8")
    os.utime(req, (at(5).timestamp(), at(5).timestamp()))
    assert hc.stuck_line(rows, g, NOW, tmp_path) is None  # an outside ask was written after the tries
    req.unlink()
    ans = tmp_path / "20261128_x_breakthrough_답.md"
    ans.write_text("답", encoding="utf-8")
    os.utime(ans, (at(5).timestamp(), at(5).timestamp()))
    assert hc.stuck_line(rows, g, NOW, tmp_path) is None  # the answer came after the tries: its ideas are being tested
    rows += [tri(6, "d"), tri(6, "e"), tri(6, "f")]  # tries after the answer that still do not raise the goal
    assert "외부 AI" in hc.stuck_line(rows, g, NOW, tmp_path)
