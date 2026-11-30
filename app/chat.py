"""Window-free parts of the helper: conversation history, feedback log, answer text helpers."""

from __future__ import annotations

import datetime
import json
import os
import re
import sys
from collections.abc import Mapping
from pathlib import Path

KEEP_TURNS = 3
STAGES = ("작업 상태 읽음", "설명서 찾는 중", "답 쓰는 중")
URL = re.compile(r"(?<![<(\[`])https?://[^\s<>()\[\]`]+[^\s<>()\[\]`.,;:'\"]")


def data_dir(platform: str = sys.platform, environ: Mapping[str, str] = os.environ, home: Path | None = None) -> Path:
    home = home or Path.home()
    if platform == "darwin":
        return home / "Library" / "Application Support" / "BlenderTutor"
    if platform == "win32":
        return Path(environ["APPDATA"]) / "BlenderTutor"
    return home / ".local" / "share" / "blender-tutor"


class Conversation:
    """Follow-up history for the engine (last KEEP_TURNS turns), cleared when another .blend file is open."""

    def __init__(self):
        self.history: list[dict] = []
        self.state: dict | None = None

    def set_state(self, state: dict) -> bool:
        """Take a new work state. Returns True when it is a different file and the history was cleared."""
        changed = self.state is not None and state.get("file") != self.state.get("file")
        if changed:
            self.history.clear()
        self.state = state
        return changed

    def add(self, question: str, answer: str) -> None:
        self.history = (self.history + [{"q": question, "a": answer}])[-KEEP_TURNS:]


def log_record(question: str, answer: str, state: dict | None, verdict: str, timings: dict, dollars: float) -> dict:
    return {"time": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "question": question,
            "answer": answer, "state": state, "verdict": verdict, "timings": timings, "dollars": dollars}


def append_log(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


def stage(marks: dict | None, has_state: bool) -> str:
    """Waiting text before the first answer text, from the engine's timing marks."""
    step = 2 if marks and "embedded" in marks else 1
    shown = STAGES[0 if has_state else 1:step + 1]
    return " → ".join(shown) + "…"


def linkify(markdown: str) -> str:
    """Make bare manual URLs clickable in Qt's Markdown (it only links <url> and [text](url))."""
    return URL.sub(lambda m: f"<{m.group(0)}>", markdown)
