from pathlib import Path

import pytest

from bench import budget


def test_free_runs_cost_nothing():
    # given or proxy answers graded on the subscription never touch the API
    assert budget.estimate(54, engine_answers=False) == 0


def test_engine_run_counts_against_cap():
    assert budget.estimate(50, engine_answers=True) > budget.CAP


def test_missing_spend_log_is_not_zero(monkeypatch, tmp_path):
    monkeypatch.setattr(budget, "spent_today", lambda now=None: None)
    assert budget.check(10, engine_answers=True)
    assert budget.check(10, engine_answers=False) is None


def test_every_bench_call_checks_the_cap(monkeypatch):
    # 11-26: menu reads in bench.cases/cards validate kept calling the API after the day's cap was reached
    monkeypatch.setattr(budget, "spent_today", lambda now=None: budget.cap_today() + 0.01)
    monkeypatch.setattr(budget, "OVER_CAP", False)
    from engine import spend
    monkeypatch.setattr(spend, "PRODUCT", Path(__file__).resolve().parent)  # past the answer-path-only stop
    client = budget.client()
    with pytest.raises(budget.CapReached):
        client.messages.create(model="claude-sonnet-5-5", max_tokens=1, messages=[])
    with pytest.raises(budget.CapReached):
        client.messages.stream(model="claude-sonnet-5-5", max_tokens=1, messages=[])


def test_unknown_spending_stops_bench_calls(monkeypatch):
    monkeypatch.setattr(budget, "spent_today", lambda now=None: None)
    monkeypatch.setattr(budget, "OVER_CAP", False)
    with pytest.raises(budget.CapReached):
        budget.guard()


def test_bench_code_has_no_unguarded_client():
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent / "bench"
    bad = [p.name for p in root.rglob("*.py")
           if p.name != "budget.py" and re.search(r"\banthropic_client\b", p.read_text(encoding="utf-8"))]
    assert not bad, f"bench code must use bench.budget.client(), not anthropic_client: {bad}"


def test_day_caps_override_the_default():
    import datetime as dt
    assert budget.cap_today(dt.datetime(2026, 11, 29, 12, tzinfo=budget.KST)) == 3.0
    assert budget.cap_today(dt.datetime(2026, 11, 30, 12, tzinfo=budget.KST)) == 5.5  # 11-30 user: +$5 after a $5 top-up
    assert budget.cap_today(dt.datetime(2026, 12, 5, 12, tzinfo=budget.KST)) == budget.CAP


def test_a_run_that_does_not_fit_under_the_cap_is_stopped_at_its_start(monkeypatch):
    monkeypatch.setattr(budget, "spent_today", lambda now=None: budget.cap_today() - 0.10)
    assert "API cap" in budget.check(50, engine_answers=True)
    assert budget.check(1, engine_answers=True) is None  # one answer still fits


def test_calls_stop_a_little_under_the_cap(monkeypatch):
    """A call is logged when it returns, so calls on their way are not in the total yet (11-28: $2.31 on a $2.30 cap)."""
    monkeypatch.setattr(budget, "OVER_CAP", False)
    monkeypatch.setattr(budget, "spent_today", lambda now=None: budget.cap_today() - budget.IN_FLIGHT / 2)
    with pytest.raises(budget.CapReached):
        budget.guard()
    monkeypatch.setattr(budget, "spent_today", lambda now=None: budget.cap_today() - 4 * budget.IN_FLIGHT)
    budget.guard()


def test_going_over_the_cap_is_off_unless_the_run_was_started_with_the_users_yes():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    assert "\nOVER_CAP = False" in (root / "bench" / "budget.py").read_text(encoding="utf-8")
    setters = [line.strip() for p in list((root / "bench").rglob("*.py")) + list((root / "engine").rglob("*.py"))
               + list((root / "scripts").rglob("*.py")) for line in p.read_text(encoding="utf-8").splitlines()
               if "OVER_CAP =" in line and not line.startswith("OVER_CAP")]
    assert setters == ["budget.OVER_CAP = args.over_cap"], setters


def test_off_the_cloud_spending_is_unknown_without_todays_copy_of_the_cloud_log(monkeypatch, tmp_path):
    # 11-30: the Mac test spent $0.23 not knowing the cloud had spent $0.26 of the day's $0.50
    from engine import spend
    log = tmp_path / "api_spend.jsonl"
    log.write_text("", encoding="utf-8")
    monkeypatch.setattr(spend, "LOG", log)
    assert budget.spent_today() is None
    (tmp_path / "api_spend_cloud.jsonl").write_text("", encoding="utf-8")
    assert budget.spent_today() == 0
