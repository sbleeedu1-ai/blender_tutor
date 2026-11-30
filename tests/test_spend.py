"""engine/spend.py: every paid call leaves its cost in the log, and today's total is what the daily cap reads.
Written after breaking each line on purpose showed no test noticed (2026-11-28)."""

import datetime as dt
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from engine import spend

FMT = "%Y-%m-%dT%H:%M:%S%z"
MILLION_IN = {"input_tokens": 1_000_000, "output_tokens": 0}


@pytest.fixture
def log(tmp_path, monkeypatch):
    path = tmp_path / "spend.jsonl"
    monkeypatch.setattr(spend, "LOG", path)
    return path


class FakeAnthropic:
    """Stands in for the API client: answers at once and reports a million input tokens."""

    def __init__(self, api_key=None):
        self.calls = []

        def create(**kw):
            self.calls.append(kw)
            return SimpleNamespace(usage=MILLION_IN)

        class Manager:
            def __enter__(self):
                return SimpleNamespace(current_message_snapshot=SimpleNamespace(usage=MILLION_IN))

            def __exit__(self, *exc):
                return False

        def stream(**kw):
            self.calls.append(kw)
            return Manager()

        self.messages = SimpleNamespace(create=create, stream=stream)


def test_no_log_means_spending_is_unknown_not_zero(log):
    assert spend.spent() is None


def test_today_adds_each_call_of_one_provider_once(log):
    now = dt.datetime.now(dt.timezone.utc)

    def line(**kw):
        return json.dumps({"time": now.strftime(FMT), "provider": "anthropic", "dollars": 0.5} | kw)
    log.write_text("\n".join([line(), line(dollars=0.25), line(provider="openai", dollars=9),
                              line(run_summary=True, dollars=9),  # repeats what the per-call rows counted
                              line(time=(now - dt.timedelta(days=3)).strftime(FMT), dollars=9)]) + "\n",
                   encoding="utf-8")
    assert spend.spent() == 0.75
    assert spend.spent(provider="openai") == 9


def test_every_call_leaves_its_cost_in_the_log(log, monkeypatch):
    monkeypatch.setattr(spend, "PRODUCT", Path(__file__).resolve().parent)  # calls made here count as product
    monkeypatch.setattr(spend.anthropic, "Anthropic", FakeAnthropic)
    client = spend.anthropic_client()
    client.messages.create(model="claude-sonnet-5-5", max_tokens=1, messages=[])
    with client.messages.stream(model="claude-haiku-5-5", max_tokens=1, messages=[]):
        pass
    rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert [(r["provider"], r["model"], r["source"]) for r in rows] == [
        ("anthropic", "claude-sonnet-5-5", "create"), ("anthropic", "claude-haiku-5-5", "stream")]
    assert [r["dollars"] for r in rows] == [spend.PRICES["claude-sonnet-5-5"][0], spend.PRICES["claude-haiku-5-5"][0]]
    assert spend.spent() == pytest.approx(sum(r["dollars"] for r in rows))


def test_a_model_without_a_price_is_stopped_before_the_call(log, monkeypatch):
    """Its cost would be logged as $0 and never reach the cap (11-28 outside review)."""
    monkeypatch.setattr(spend, "PRODUCT", Path(__file__).resolve().parent)  # calls made here count as product
    monkeypatch.setattr(spend.anthropic, "Anthropic", FakeAnthropic)
    client = spend.anthropic_client()
    with pytest.raises(ValueError, match="no price"):
        client.messages.create(model="claude-new-9", max_tokens=1, messages=[])
    with pytest.raises(ValueError, match="no price"):
        client.messages.stream(model="claude-new-9", max_tokens=1, messages=[])
    assert client.calls == [] and not log.exists()


def test_the_other_machines_copied_log_counts_once(log):
    # 11-30: the cloud read $0.26 while the Mac had spent another $0.23 under the same $0.50 cap
    now = dt.datetime.now(dt.timezone.utc).strftime(FMT)
    row = json.dumps({"time": now, "provider": "anthropic", "model": "m", "dollars": 0.25})
    log.write_text(row + "\n" + row + "\n", encoding="utf-8")  # two parallel calls in one second both count
    mac = log.with_name(f"{log.stem}_mac{log.suffix}")
    mac.write_text(row + "\n" + json.dumps({"time": now, "provider": "anthropic", "model": "m", "dollars": 0.1})
                   + "\n", encoding="utf-8")  # the first row is a copy of a cloud row
    assert spend.copies() == [mac]
    assert spend.spent() == pytest.approx(0.6)
