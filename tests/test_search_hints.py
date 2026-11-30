"""Scene facts a question does not name get their own manual slots (engine/state.search_hints, Engine.retrieve)."""

import threading
from types import SimpleNamespace

import numpy as np

from engine import answer
from engine.search import Chunk
from engine.state import search_hints


def test_hints_come_from_scene_facts_only():
    assert search_hints(None) == [] and search_hints({"objects": [{"name": "Cube"}]}) == []
    s = {"objects": [{"name": "Box", "no_uv_map": True, "health": {"faces_flipped_vs_recalc_outside": 3}}],
         "annotations": [{"layer": "Note", "strokes": 2, "hidden": False}], "views": [{"persp": "ORTHO"}]}
    hints = search_hints(s)
    assert len(hints) == 4 and "UV map" in hints[0] and "Annotat" in hints[1]


class FakeManual:
    def search(self, vec, question="", k=8):
        tag = int(vec[0])  # the fake embedding is the text's index
        return [Chunk(key=f"{tag}-{i}", url=f"u{tag}-{i}", title="", text="") for i in range(k)]


def test_each_hint_gets_its_own_slots_and_k_stays(monkeypatch):
    e = answer.Engine.__new__(answer.Engine)
    e.k, e.manual, e.openai, e._local = 6, FakeManual(), None, threading.local()
    e.cards = SimpleNamespace(match=lambda vec: [])
    e.search_terms = lambda q, h: ("terms", None)
    monkeypatch.setattr(answer, "embed", lambda texts, client: [np.array([i, 1.0]) for i in range(len(texts))])
    state = {"objects": [{"name": "Box", "no_uv_map": True}], "annotations": [{"layer": "N", "strokes": 1,
                                                                                 "hidden": False}]}
    urls = [c.url for c in e.retrieve("q", [], answer.Trace(route="t"), state)]
    assert len(urls) == 6 and {"u2-0", "u2-1", "u3-0", "u3-1"} <= set(urls)  # two slots for each fact
    assert [c.url for c in e.retrieve("q", [], answer.Trace(route="t"))] == [f"u1-{i}" for i in range(6)]
