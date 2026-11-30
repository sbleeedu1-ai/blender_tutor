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


# --- zero-API curriculum course recommendation --------------------------------------------------

CURRICULUM_JSON = Path(__file__).resolve().parent.parent / "addon" / "blender_tutor" / "curriculum.json"
_curriculum_cache: dict | None = None

DIRECTION_RE = re.compile(
    r"(뭐\s*부터|무엇\s*부터|어디\s*부터|어떻게\s*시작|처음인데|초보|입문|뭘\s*배워|무엇을\s*배워|뭘\s*해야"
    r"|배울\s*방향|공부\s*순서|학습\s*순서|연습\s*과정|따라\s*하기|커리큘럼|과정\s*(있|추천|알려|뭐)"
    r"|코스\s*(있|추천)|추천\s*(해|과정|강의)|배우고\s*싶|공부하고\s*싶|입문하고\s*싶|시작하고\s*싶)"
)
TROUBLESHOOT_RE = re.compile(r"(안\s*돼|안\s*되|오류|에러|안\s*보여|안\s*찍|깨져|안\s*먹|왜\s*이래|고장)")

BRANCH_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("D4", ("애니메이션", "애니메이팅", "영상", "리깅", "움직임", "키프레임")),
    ("D1", ("게임 캐릭터", "캐릭터", "인물", "스컬프팅")),
    ("D2", ("게임 배경", "게임 소품", "소품", "로우폴리", "모듈")),
    ("D3", ("테크니컬", "파이썬", "스크립트", "자동화", "애드온 개발")),
    ("D5", ("vfx", "합성", "트래킹", "실사")),
    ("D6", ("건축", "실내", "인테리어", "도면", "방 만들")),
    ("D7", ("모션그래픽", "모션 그래픽", "제품", "광고")),
    ("D8", ("3d 프린", "프린팅", "프린터", "출력", "stl")),
    ("D9", ("피규어", "조각 출력")),
    ("D10", ("환경", "배경", "풍경", "지형")),
    ("D11", ("툰", "만화", "웹툰", "npr", "셀 셰이딩", "애니 배경")),
)

COURSE_NAMES = {"sword": "검 만들기", "shield": "방패 만들기", "photo": "첫 사진 찍기"}


def _load_curriculum_data() -> dict:
    global _curriculum_cache
    if _curriculum_cache is None:
        try:
            _curriculum_cache = json.loads(CURRICULUM_JSON.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _curriculum_cache = {"units": [], "branches": []}
    return _curriculum_cache


def _match_branch(question: str, data: dict) -> dict | None:
    low = question.lower()
    branches = {b["id"]: b for b in data.get("branches", [])}
    candidates = [
        (len(k), idx, bid)
        for idx, (bid, keywords) in enumerate(BRANCH_KEYWORDS)
        if bid in branches
        for k in keywords
        if k in low
    ]
    if not candidates:
        return None
    # Prefer the most specific (longest) keyword match so "조각 출력" beats "출력" and "애니 배경" beats "배경"
    _, _, best_bid = min(candidates, key=lambda item: (-item[0], item[1]))
    return branches[best_bid]


def _basics_finished(curriculum_view: dict | None) -> bool:
    if not curriculum_view:
        return False
    base = curriculum_view.get("base")
    if isinstance(base, (list, tuple)) and len(base) == 2 and base[1] > 0:
        return base[0] >= base[1]
    return False


def _first_basic_course(data: dict, courses: list[dict] | None) -> tuple[str, str, str, str]:
    """Return (course_id, step_label, course_name, unit_label) for the first basic course in curriculum.json."""
    names = dict(COURSE_NAMES)
    for c in courses or ():
        if c.get("id") and c.get("name"):
            names[c["id"]] = c["name"]
    for unit in data.get("units", []):
        if unit.get("track") == "F" and unit.get("courses"):
            cid, steps = next(iter(unit["courses"].items()))
            step = steps[0] if steps else ""
            return cid, step, names.get(cid, cid), f"{unit['id']} {unit['name']}"
    return "sword", "view-navigate", names.get("sword", "검 만들기"), "F00 화면과 작업 대상"


def recommend_course(
    question: str,
    curriculum_view: dict | None = None,
    courses: list[dict] | None = None,
    curriculum_data: dict | None = None,
) -> dict | None:
    """Zero-API curriculum recommendation for learning-direction questions.
    Returns None for non-learning questions, or a dict with {action, line, label, ...} for the [이 과정 시작] button."""
    q = (question or "").strip()
    if not q or not DIRECTION_RE.search(q):
        return None
    if TROUBLESHOOT_RE.search(q) and "과정" not in q and "커리큘럼" not in q and "뭐부터" not in q:
        return None
    data = curriculum_data if curriculum_data is not None else _load_curriculum_data()
    branch = _match_branch(q, data)
    units_by_id = {u["id"]: u for u in data.get("units", [])}

    if not _basics_finished(curriculum_view):
        cid, step, cname, ulabel = _first_basic_course(data, courses)
        if branch and branch["id"] != "basic":
            line = f"추천 과정: 기초 첫 과정 「{cname} ({ulabel})」 — {branch['name']} 갈래 전에 기본 조작부터 익혀 보세요."
        else:
            line = f"추천 과정: 기초 첫 과정 「{cname} ({ulabel})」 — 화면 조작부터 첫 작품 완성까지 따라 해 보세요."
        return {
            "action": "start", "course": cid, "step": step,
            "name": cname, "unit": ulabel.split(" ", 1)[0], "line": line,
        }

    # Basics are finished: pick the matching branch's first unit, or the curriculum's next unit
    if branch and branch["id"] != "basic" and branch.get("path"):
        first_uid = branch["path"][0]
        unit = units_by_id.get(first_uid)
        if unit:
            if unit.get("courses"):
                cid, steps = next(iter(unit["courses"].items()))
                cname = next((c["name"] for c in (courses or ()) if c.get("id") == cid), COURSE_NAMES.get(cid, cid))
                return {
                    "action": "start", "course": cid, "step": steps[0] if steps else "",
                    "name": cname, "unit": first_uid,
                    "line": f"추천 과정: {branch['name']} · 「{first_uid} {unit['name']}」({cname})부터 시작해 보세요.",
                }
            return {
                "action": "branch", "goal": branch["id"], "unit": first_uid,
                "name": f"{first_uid} {unit['name']}",
                "line": f"추천 과정: {branch['name']} 갈래 첫 단원 「{first_uid} {unit['name']}」부터 시작해 보세요.",
            }

    nxt = (curriculum_view or {}).get("next")
    if nxt and nxt.get("action") == "course" and nxt.get("value"):
        cname = nxt.get("course_name") or COURSE_NAMES.get(nxt["value"], nxt["value"])
        return {
            "action": "start", "course": nxt["value"], "step": nxt.get("step", ""),
            "name": cname, "unit": nxt.get("id", ""),
            "line": f"추천 과정: 다음 단원 「{nxt.get('id', '')} {nxt.get('name', '')}」({cname})를 이어서 해 보세요.",
        }
    cid, step, cname, ulabel = _first_basic_course(data, courses)
    return {
        "action": "start", "course": cid, "step": step,
        "name": cname, "unit": ulabel.split(" ", 1)[0],
        "line": f"추천 과정: 「{cname} ({ulabel})」로 연습을 시작해 보세요.",
    }


def append_recommendation(answer: str, rec: dict | None) -> str:
    """Insert rec['line'] at the end of the answer body (right before trailing '근거:' lines)."""
    if not rec or not rec.get("line"):
        return answer
    line = rec["line"]
    if line in answer:
        return answer
    lines = answer.rstrip().splitlines()
    insert_at = len(lines)
    for i in range(len(lines) - 1, -1, -1):
        s = lines[i].strip()
        if not s or re.match(r"^(?:[-*•]\s*)?근거\s*[:：]", s) or re.match(r"^https?://", s):
            insert_at = i
        else:
            break
    head = "\n".join(lines[:insert_at]).rstrip()
    tail = "\n".join(lines[insert_at:]).strip()
    parts = [p for p in (head, line, tail) if p]
    return "\n\n".join(parts)
