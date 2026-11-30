"""Every paid API call goes through here and leaves one line in the spend log, so the daily cap and the hourly
check read real spending, not an estimate (11-26: grading calls were missing from the log).

Log: $BT_SPEND_LOG, else /mnt/project-files/v2/api_spend.jsonl in the cloud, else data/api_spend.jsonl.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
import threading
from pathlib import Path

import anthropic

ROOT = Path(__file__).resolve().parent.parent
_CLOUD = Path("/mnt/project-files/v2/api_spend.jsonl")
LOG = Path(os.environ.get("BT_SPEND_LOG") or (_CLOUD if _CLOUD.parent.is_dir() else ROOT / "data" / "api_spend.jsonl"))
KST = dt.timezone(dt.timedelta(hours=9))
PRICES = {  # $ per 1M tokens (input, output, cache read)
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10),
    "claude-opus-5-5": (4.00, 20.00, 0.20),
}
EMBED_PRICE = 0.13  # text-embedding-3-large, $ per 1M tokens
_lock = threading.Lock()


def cost(model: str, usage) -> float:
    i, o, cr = PRICES.get(model, (0, 0, 0))
    u = usage if isinstance(usage, dict) else usage.model_dump()
    cache_w = u.get("cache_creation_input_tokens") or 0
    cache_r = u.get("cache_read_input_tokens") or 0
    return ((u.get("input_tokens", 0) + cache_w * 1.25) * i + cache_r * cr + u.get("output_tokens", 0) * o) / 1e6


def log(provider: str, model: str, dollars: float, source: str = "") -> None:
    row = {"time": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S%z"), "provider": provider,
           "model": model, "dollars": round(dollars, 6), "source": source or os.environ.get("BT_SPEND_SOURCE", "")}
    with _lock:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")


def copies() -> list[Path]:
    """Other machines' spend logs copied next to this one (api_spend_mac.jsonl in the cloud, api_spend_cloud.jsonl
    on the Mac). The cap is one balance, but each machine wrote only its own log, so on 11-30 the cloud read $0.26
    spent while the Mac had spent another $0.23 under the same $0.50 cap."""
    return sorted(p for p in LOG.parent.glob(f"{LOG.stem}_*{LOG.suffix}") if p != LOG)


def spent(day: dt.date | None = None, provider: str = "anthropic") -> float | None:
    """Dollars logged on this KST day (default today) in this log and its copies(); None when this machine has no
    log (spending unknown, not zero). A row found in two files (a copy of a copy) counts once."""
    day = day or dt.datetime.now(KST).date()
    if not LOG.exists():
        return None
    total, earlier = 0.0, set()
    for path in [LOG, *copies()]:
        here = set()
        for line in path.read_text(encoding="utf-8").splitlines():
            r = json.loads(line) if line.strip() else {}
            if r.get("provider", "anthropic") != provider or r.get("run_summary"):
                continue  # run_summary rows repeat what per-call rows already counted
            key = (r["time"], r.get("model"), r.get("dollars"), r.get("source"))
            here.add(key)
            if key in earlier:
                continue  # parallel calls can share a second and a price, so only rows of another file are repeats
            t = dt.datetime.strptime(r["time"], "%Y-%m-%dT%H:%M:%S%z").astimezone(KST)
            if t.date() == day:
                total += r.get("dollars") or 0
        earlier |= here
    return total


class _LoggedStream:
    def __init__(self, manager, model):
        self.manager, self.model = manager, model

    def __enter__(self):
        self.stream = self.manager.__enter__()
        return self.stream

    def __exit__(self, *exc):
        snap = self.stream.current_message_snapshot
        if snap is not None and snap.usage is not None:
            log("anthropic", self.model, cost(self.model, snap.usage), "stream")
        return self.manager.__exit__(*exc)


def priced(model: str) -> None:
    """cost() counts a model it has no price for as $0, so its calls would never reach the daily cap
    (11-28 outside review). Such a call is stopped before it is made."""
    if model not in PRICES:
        raise ValueError(f"no price for model {model!r} in engine/spend.py PRICES: add it first, or the spend log "
                         "and the daily cap would not see what this call costs")


# 11-30 user: "API 는 이거에만 쓰게끔" (the product's answer path). A paid call is made only from engine/ code (the
# answer, its search terms); translating, grading, menu reading and proxy answers go to subscription workers.
PRODUCT = ROOT / "engine"


def product_caller(depth: int = 2) -> None:
    """Stop a paid call whose caller is not in engine/ (11-30: nine bench runs graded on the API spent $2.68)."""
    path = Path(sys._getframe(depth).f_code.co_filename).resolve()
    if PRODUCT not in path.parents:
        raise PermissionError(f"paid API call from {path}: the API is for the product's answer path (engine/) only; "
                              "use a subscription worker (bench.evaluate --offline)")


def anthropic_client(guard=None) -> anthropic.Anthropic:
    """The only way this project makes an Anthropic client: create and stream calls log their cost and must come
    from engine/ (product_caller). `guard`, when given, runs before every call and raises to stop it
    (bench.budget.client: the daily cap)."""
    key = os.environ.get("BT_ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_API_KEY")
    client = anthropic.Anthropic(api_key=key)
    create, stream = client.messages.create, client.messages.stream

    def logged_create(**kw):
        product_caller()
        priced(kw["model"])
        if guard:
            guard()
        r = create(**kw)
        log("anthropic", kw["model"], cost(kw["model"], r.usage), "create")
        return r

    def logged_stream(**kw):
        product_caller()
        priced(kw["model"])
        if guard:
            guard()
        return _LoggedStream(stream(**kw), kw["model"])

    client.messages.create, client.messages.stream = logged_create, logged_stream
    return client


def log_embedding(model: str, total_tokens: int) -> None:
    log("openai", model, EMBED_PRICE * total_tokens / 1e6, "embed")
