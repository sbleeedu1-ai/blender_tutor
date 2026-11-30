"""Answer engine v2: (1) answer card if one matches -> (2) one search + one answer.

    from engine.answer import Engine
    eng = Engine()
    for piece in eng.stream(question, state, history): print(piece, end="")
    eng.last  # timings, chunks used, tokens, dollars
"""

from __future__ import annotations

import functools
import hashlib
import json
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from engine.search import Manual, embed
from engine.state import search_hints, state_text

ROOT = Path(__file__).resolve().parent.parent
PROMPTS = ROOT / "engine" / "prompts"
CORRECTIONS = ROOT / "content" / "corrections.md"
MENU_NAMES = ROOT / "data" / "menu_names" / "menu_names.json"
CARDS = ROOT / "content" / "cards"
CARD_VECTORS = ROOT / "data" / "vectors"
TERMS_CACHE = ROOT / "data" / "cache" / "search_terms.json"  # same prompt + question -> same terms, no API call
HINTS, HINT_K = 2, 2  # scene facts searched on their own, and manual slots each (of k)
CARD_MIN_SCORE = 0.5  # cosine between the search terms and a card's situation + search words
# Header menus and editors an answer names even when the manual pieces do not (Edit Mode: Edge > Subdivide).
HEADER_MENUS = ("File Edit Render Window Help View Select Add Object Mesh Vertex Edge Face UV Curve Image Node "
                "Modifiers Properties Outliner Shader Editor Preferences Viewport Shading Overlays Mode")


class Cards:
    """Answer cards: Blender-checked fixes for common situations, found by the same query vector as the manual."""

    def __init__(self, folder: Path = CARDS, openai_client=None):
        self.cards = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))]
        self.vectors = self._vectors(openai_client) if self.cards else np.zeros((0, 1), np.float32)

    @staticmethod
    def key_text(card: dict) -> str:
        return " ".join(card.get("situation", [])) + " " + card.get("search", "")

    def _vectors(self, client) -> np.ndarray:
        import hashlib
        texts = [self.key_text(c) for c in self.cards]
        digest = hashlib.sha1(json.dumps(texts, ensure_ascii=False).encode()).hexdigest()[:12]
        path = CARD_VECTORS / f"cards_{digest}.npy"
        if path.exists():
            return np.load(path)
        vecs = embed(texts, client)
        vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        np.save(path, vecs)
        return vecs

    def match(self, vec: np.ndarray, n: int = 2) -> list[tuple[float, dict]]:
        if not self.cards:
            return []
        scores = self.vectors @ (vec / np.linalg.norm(vec))
        best = np.argsort(-scores)[:n]
        return [(float(scores[i]), self.cards[i]) for i in best if scores[i] >= CARD_MIN_SCORE]

    @staticmethod
    def text(card: dict) -> str:
        steps = "\n".join(f"{i + 1}. {st}" for i, st in enumerate(card["steps"]))
        out = f"상황: {' / '.join(card['situation'])}\n원인: {card['cause']}\n조작:\n{steps}\n확인: {card['check']}"
        if card.get("not"):
            out += f"\n주의: {card['not']}"
        return out + "\n근거: " + ", ".join(card.get("refs", []))


@functools.cache
def _ko_table() -> list[tuple[re.Pattern, str, str]]:
    """English UI name -> the Korean text Blender 5.2 shows (from its own translation), longest names first."""
    rows = []
    for e in json.loads(MENU_NAMES.read_text(encoding="utf-8")):
        tr = e.get("translations") or []
        # The same English can show differently by place: menu items use the Operator context
        # (Merge by Distance -> 거리로 병합), panel labels the default one (거리별 머지). Give every form.
        forms = list(dict.fromkeys(t["korean"] for t in tr if t["korean"] != e["english"]))
        if forms and len(e["english"]) > 2:
            ctx = {t["korean"]: "/".join(t["contexts"]) for t in tr}
            ko = " 또는 ".join(f"{f} ({'메뉴·조작' if 'Operator' in ctx[f] else '칸·제목'})" if len(forms) > 1 else f
                              for f in forms)
            rows.append((re.compile(r"\b" + re.escape(e["english"]) + r"\b"), e["english"], ko))
    return sorted(rows, key=lambda r: -len(r[1]))


def ko_names(text: str, limit: int = 120) -> str:
    """'English = 한국어' lines for the UI names that appear in the text."""
    out = [f"{en} = {ko}" for pat, en, ko in _ko_table() if pat.search(text)]
    return "\n".join(out[:limit])
from engine.spend import EMBED_PRICE, PRICES, anthropic_client, cost  # noqa: E402,F401  (re-exported)


@dataclass
class Trace:
    t0: float = field(default_factory=time.time)
    marks: dict = field(default_factory=dict)
    queries: str = ""
    chunks: list = field(default_factory=list)
    cards: list = field(default_factory=list)
    usage: dict = field(default_factory=dict)
    dollars: float = 0.0
    route: str = ""

    def mark(self, name):
        self.marks[name] = round(time.time() - self.t0, 3)


_terms_lock = threading.Lock()


class Engine:
    def __init__(self, model: str = "claude-sonnet-5-5", rewrite_model: str = "claude-haiku-5-5", k: int = 18,
                 effort: str | None = None, manual: Manual | None = None, thinking: str | None = None):
        self.model, self.rewrite_model, self.k, self.effort = model, rewrite_model, k, effort
        self.thinking = thinking  # None: the model's default below
        self.manual = manual or Manual()
        self.client = anthropic_client()
        import openai
        self.openai = openai.OpenAI()
        self.system = (PROMPTS / "answer_system.md").read_text(encoding="utf-8")
        if CORRECTIONS.exists():
            self.system += "\n\n" + CORRECTIONS.read_text(encoding="utf-8")
        self.rewrite_prompt = (PROMPTS / "search_terms.md").read_text(encoding="utf-8")
        self.cards = Cards(openai_client=self.openai)
        self._local = threading.local()  # the bench asks from several threads at once
        self.latest: Trace | None = None  # last trace from any thread: the helper window's waiting text reads it

    @property
    def last(self) -> Trace | None:
        """Trace of the last question asked from this thread."""
        return getattr(self._local, "trace", None)

    def warm(self):
        """Load vectors and open connections before the first question."""
        self.manual._vectors, self.manual._names, self.manual._by_key  # noqa: B018

    # -- (2) one search -------------------------------------------------------------------
    def search_terms(self, question: str, history: list[dict]) -> tuple[str, object]:
        prev = "\n".join(f"Earlier question: {h['q']}" for h in history[-2:])
        content = self.rewrite_prompt + (prev + "\n" if prev else "") + "Question: " + question
        key = hashlib.sha1((self.rewrite_model + content).encode()).hexdigest()
        with _terms_lock:
            cache = json.loads(TERMS_CACHE.read_text(encoding="utf-8")) if TERMS_CACHE.exists() else {}
        if key in cache:
            return cache[key], None
        r = self.client.messages.create(
            model=self.rewrite_model, max_tokens=200, thinking={"type": "disabled"},
            messages=[{"role": "user", "content": content}],
        )
        terms = next((b.text for b in r.content if b.type == "text"), "").strip()
        with _terms_lock:
            cache = json.loads(TERMS_CACHE.read_text(encoding="utf-8")) if TERMS_CACHE.exists() else {}
            cache[key] = terms
            TERMS_CACHE.parent.mkdir(parents=True, exist_ok=True)
            TERMS_CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        return terms, r.usage

    def retrieve(self, question: str, history: list[dict], trace: Trace, state: dict | None = None):
        terms, usage = self.search_terms(question, history)
        hints = search_hints(state)[:HINTS]  # scene facts the question does not name (state.search_hints)
        trace.queries = terms + "".join(f" | {h}" for h in hints)
        trace.mark("terms")
        # cards are matched on the terms alone; the manual on terms + the question itself (dev 54 page hit
        # 39-41/49 vs 36-37 for terms alone, 11-26)
        vec, both, *hint_vecs = embed([terms, terms + "\n" + question, *hints], self.openai)
        trace.mark("embedded")
        # each scene fact gets its own few manual slots: added to the terms it was outweighed (11-30: E21 'no UV
        # map' appended to the terms still brought no UV page)
        chunks = []
        for hv in hint_vecs:
            chunks += [c for c in self.manual.search(hv, k=HINT_K) if c.url not in {x.url for x in chunks}]
        seen = {c.url for c in chunks}
        main = [c for c in self.manual.search(both, question + " " + terms, k=self.k) if c.url not in seen]
        chunks = main[:max(0, self.k - len(chunks))] + chunks
        self._local.cards = self.cards.match(vec)
        trace.cards = [{"id": c["id"], "score": round(sc, 3)} for sc, c in self._local.cards]
        trace.chunks = [{"url": c.url, "score": round(c.score, 3)} for c in chunks]
        trace.dollars += (cost(self.rewrite_model, usage) if usage else 0) + EMBED_PRICE * 150 / 1e6
        return chunks

    # -- answer ---------------------------------------------------------------------------
    def messages(self, question: str, state: dict | None, history: list[dict], chunks) -> list[dict]:
        manual = "\n\n".join(f"[{i + 1}] {c.title}\n{c.url}\n{c.text}" for i, c in enumerate(chunks))
        msgs = []
        for h in history:
            msgs += [{"role": "user", "content": h["q"]}, {"role": "assistant", "content": h["a"]}]
        names = "\n".join(dict.fromkeys((ko_names(HEADER_MENUS) + "\n" + ko_names(manual + question)).splitlines())) if state and str(state.get("language", "")).startswith("ko") else ""
        if names:  # a Korean screen shows translated labels; give the real ones instead of letting the model guess
            manual += "\n\n<ko_screen_names>\n" + names + "\n</ko_screen_names>"
        cards = getattr(self._local, "cards", [])
        body = (f"<manual>\n{manual}\n</manual>\n\n<work_state>\n{state_text(state) if state else '(없음)'}\n"
                f"</work_state>\n\n<question>\n{question}\n</question>")
        if cards:  # checked on the Blender 5.2 screen; used when the situation fits the question and work_state
            body = "<cards>\n" + "\n\n".join(Cards.text(c) for _, c in cards) + "\n</cards>\n\n" + body
        msgs.append({"role": "user", "content": body})
        return msgs

    def stream(self, question: str, state: dict | None = None, history: list[dict] | None = None):
        history = history or []
        trace = self._local.trace = self.latest = Trace(route="search")
        chunks = self.retrieve(question, history, trace, state)
        kwargs = {}
        if self.effort:
            kwargs["output_config"] = {"effort": self.effort}
        if self.thinking:
            kwargs["thinking"] = {"type": self.thinking}
        elif self.model.startswith("claude-haiku"):
            kwargs["thinking"] = {"type": "disabled"}
        else:  # a short think: Sonnet 54 dev questions 41 solved vs 39 without, first text 2.3 s (11-25)
            kwargs["thinking"] = {"type": "adaptive"}
            kwargs.setdefault("output_config", {"effort": "low"})
        with self.client.messages.stream(
            model=self.model, max_tokens=4000,
            system=[{"type": "text", "text": self.system, "cache_control": {"type": "ephemeral"}}],
            messages=self.messages(question, state, history, chunks), **kwargs,
        ) as s:
            first = True
            for text in s.text_stream:
                if first and text.strip():
                    trace.mark("first_text")
                    first = False
                yield text
            final = s.get_final_message()
        trace.mark("done")
        trace.usage = final.usage.model_dump()
        trace.dollars += cost(self.model, final.usage)

    def answer(self, question: str, state: dict | None = None, history: list[dict] | None = None) -> str:
        return "".join(self.stream(question, state, history))


def _np_default(o):
    if isinstance(o, np.floating):
        return float(o)
    raise TypeError(type(o))


def trace_json(trace: Trace) -> str:
    return json.dumps(trace.__dict__, ensure_ascii=False, default=_np_default)
