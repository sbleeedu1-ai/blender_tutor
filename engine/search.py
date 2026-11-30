"""Manual search: one embedding call for the question, cosine over the 8,988 Blender 5.2 manual chunks,
plus a small boost for chunks whose screen names (English UI labels) appear in the question."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
EMBED_MODEL = "text-embedding-3-large"
MANUAL_URL = "https://docs.blender.org/manual/en/5.2/"


@dataclass
class Chunk:
    key: str
    url: str
    title: str
    text: str
    score: float = 0.0


class Manual:
    def __init__(self, data: Path = DATA):
        self.data = data

    @cached_property
    def chunks(self) -> list[dict]:
        with open(self.data / "chunks" / "manual_chunks.jsonl", encoding="utf-8") as f:
            return [json.loads(line) for line in f]

    @cached_property
    def _vectors(self):
        z = np.load(self.data / "vectors" / f"manual_{EMBED_MODEL}.npz")
        keys = [str(k) for k in z["keys"]]
        v = z["vectors"].astype(np.float32)
        v /= np.linalg.norm(v, axis=1, keepdims=True)
        return keys, v

    @cached_property
    def _by_key(self) -> dict[str, dict]:
        # vector keys are "<page>#<anchor>/<n>" in the same order as the chunk file
        keys, _ = self._vectors
        return dict(zip(keys, self.chunks, strict=True))

    @cached_property
    def _names(self) -> list[tuple[re.Pattern, list[int]]]:
        """English UI names (from chunk ui_names/options) -> chunk indices, for exact-name boosts."""
        index: dict[str, set[int]] = {}
        for i, c in enumerate(self.chunks):
            for name in set(c.get("ui_names") or []) | set(c.get("options") or []) | {c.get("page_title", "")}:
                if isinstance(name, str) and 3 <= len(name) <= 40:
                    index.setdefault(name.lower(), set()).add(i)
        return [(re.compile(r"(?<![a-z])" + re.escape(n) + r"(?![a-z])"), sorted(ix)) for n, ix in index.items()
                if len(ix) <= 30]

    def chunk(self, key: str) -> Chunk:
        c = self._by_key[key]
        return Chunk(key=key, url=c["url"], title=" > ".join([c["page_title"], *c.get("headings", [])]),
                     text=c["text"])

    def search(self, query_vector: np.ndarray, question: str = "", k: int = 8) -> list[Chunk]:
        keys, v = self._vectors
        q = query_vector.astype(np.float32)
        q /= np.linalg.norm(q)
        scores = v @ q
        low = question.lower()
        if low:
            for pattern, ix in self._names:
                if pattern.search(low):
                    scores[ix] += 0.04
        top = np.argsort(-scores)[:k]
        out = []
        for i in top:
            ch = self.chunk(keys[i])
            ch.score = float(scores[i])
            out.append(ch)
        return out


def embed(texts: list[str], client=None) -> np.ndarray:
    import openai

    client = client or openai.OpenAI()
    res = client.embeddings.create(model=EMBED_MODEL, input=texts)
    from engine.spend import log_embedding
    log_embedding(EMBED_MODEL, res.usage.total_tokens)
    return np.array([d.embedding for d in res.data], dtype=np.float32)
