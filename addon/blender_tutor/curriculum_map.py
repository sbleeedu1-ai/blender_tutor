"""커리큘럼 지도: 단원·갈래·진도·다음 할 것. Blender 없이 돈다(curriculum.py가 화면을, scripts/class_report.py가 강사용 표를 맡는다).

진도는 학습자 컴퓨터의 JSON 파일 하나다(파일마다 따로인 따라 하기 진행과 달리 여러 .blend를 건너 이어진다).
단원은 두 가지로 끝난다. ① 따라 하기 과정에서 그 단원에 묶인 단계를 모두 마치면 저절로(auto),
② 단원 끝 작품 검사(scene_review.py)를 모두 통과하면(review),
③ 과정이 없는 단원은 학습자가 점검 문장을 보고 [했어요]를 누르면(self).
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
CURRICULUM = HERE / "curriculum.json"
VERSION = 1
STUCK_MINUTES = 20   # 한 단계에 이만큼 머물면 강사 표에 '도움이 필요해 보여요'
AWAY_DAYS = 7        # 이만큼 안 들어오면 '쉬는 중'


def load(path: Path = CURRICULUM) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_progress() -> dict:
    return {"version": VERSION, "id": uuid.uuid4().hex[:12], "learner": "", "goal": "basic", "units": {}, "courses": {}, "current": None,
            "last_active": None}


def units_by_id(cur: dict) -> dict[str, dict]:
    return {u["id"]: u for u in cur["units"]}


def branch(cur: dict, goal: str) -> dict:
    return next((b for b in cur["branches"] if b["id"] == goal), cur["branches"][0])


def path_for(cur: dict, goal: str) -> list[str]:
    """기초만 고르면 기초 전체. 갈래를 고르면 그 갈래의 심화 → 그 갈래의 실무(겹치면 한 번만), 기초는 넣지 않는다
    (11-30 사용자 "VFX 선택 상태에서는 기초가 보일 필요가 없다", "모든 심화과정에서"). 그래서 [다음]·진도 막대도 기초를 세지 않는다.
    실무 단원은 갈래마다 골라 둔 것만 쓴다(11-30 사용자 "실무 적용이 갈래마다 갈려야 한다면 그것도 다 따로")."""
    chosen = branch(cur, goal)
    out = [u["id"] for u in cur["units"] if u["track"] == "F"] if chosen["id"] == "basic" else []
    units = units_by_id(cur)
    picked = chosen["path"]
    for uid in [u for u in picked if units.get(u, {}).get("track") != "P"] + [u for u in picked if units.get(u, {}).get("track") == "P"]:
        if uid not in out:
            out.append(uid)
    return out


def unlocked(cur: dict, progress: dict) -> bool:
    """심화 갈래를 고를 수 있나: 기초를 다 끝냈거나 [기초 건너뛰기]를 눌렀을 때(11-30 사용자: 처음엔 기초만 보이는 나무 구조)."""
    base = [u["id"] for u in cur["units"] if u["track"] == "F"]
    done = done_units(cur, progress)
    chose = progress.get("goal", "basic") != "basic"  # a branch picked before this lock existed stays open
    return bool(progress.get("unlocked")) or chose or all(uid in done for uid in base)


def auto_done(unit: dict, courses: dict) -> bool:
    """묶인 과정 가운데 하나라도 그 단원의 단계를 모두 마쳤으면 참. 도우미가 대신 해 준 단계가 있으면 그 과정으로는 치지 않는다
    (도움 받음: 작품 검사나 [했어요]로 끝낸다. "해냈다"를 지키려는 것, 09 초안 4-5)."""
    for cid, labels in unit.get("courses", {}).items():
        rec = courses.get(cid, {})
        finished, helped = set(rec.get("finished", [])), set(rec.get("helped", []))
        if labels and set(labels) <= finished and not set(labels) & helped:
            return True
    return False


def helped_units(cur: dict, progress: dict) -> list[str]:
    """도우미가 대신 해 준 단계가 든 단원(강사 표에 '도움 받음'으로)."""
    courses = progress.get("courses", {})
    return [u["id"] for u in cur["units"]
            if any(set(labels) & set(courses.get(cid, {}).get("helped", [])) for cid, labels in u.get("courses", {}).items())]


def done_units(cur: dict, progress: dict) -> dict[str, str]:
    """단원 id -> 'auto' | 'review' | 'self'."""
    out = {}
    for unit in cur["units"]:
        if auto_done(unit, progress.get("courses", {})):
            out[unit["id"]] = "auto"
        elif unit["id"] in progress.get("units", {}):
            out[unit["id"]] = progress["units"][unit["id"]].get("how", "self")
    return out


def unit_for_step(cur: dict, course_id: str, step_label: str) -> dict | None:
    """(course_id, step_label)이 속한 단원, 없으면 None."""
    for unit in cur["units"]:
        if step_label in unit.get("courses", {}).get(course_id, ()):
            return unit
    return None


def next_unit(cur: dict, progress: dict) -> dict | None:
    """내 길에서 고른 단원(전체 지도에서 눌러 고른 것 — 완료(✓) 단원 포함), 아니면 아직 안 끝낸 첫 단원(다 끝냈으면 None).
    건너뛴 앞 단원은 끝낸 것으로 치지 않고 그대로 둔다(11-30 사용자)."""
    done = done_units(cur, progress)
    units = units_by_id(cur)
    path = path_for(cur, progress.get("goal", "basic"))
    pick = progress.get("pick")
    if pick in path:
        return units[pick]
    return next((units[uid] for uid in path if uid not in done), None)


def action_for(unit: dict, progress: dict, course_ids: list[str], replay: bool = False) -> tuple[str, object]:
    """다음 할 것을 무엇으로 하나: ('course', id) 따라 하기 / ('video', n) 영상 / ('self', None) 점검 문장 보고 [했어요].
    replay=True(완료 단원 다시 하기)이면 묶인 과정이 이미 끝났어도 첫 과정을 돌려준다."""
    for cid in unit.get("courses", {}):
        if cid in course_ids and not progress.get("courses", {}).get(cid, {}).get("complete"):
            return "course", cid
    if replay:
        for cid in unit.get("courses", {}):
            if cid in course_ids:
                return "course", cid
    if unit.get("videos"):
        return "video", unit["videos"][0]
    return "self", None


def counts(cur: dict, progress: dict) -> dict[str, tuple[int, int]]:
    """'F'(기초)와 'path'(내 길 전체)의 (끝낸 수, 전체 수)."""
    done = done_units(cur, progress)
    base = [u["id"] for u in cur["units"] if u["track"] == "F"]
    path = path_for(cur, progress.get("goal", "basic"))
    return {"F": (sum(u in done for u in base), len(base)), "path": (sum(u in done for u in path), len(path))}


def observe(progress: dict, state: dict | None, now: str | None = None) -> str | None:
    """따라 하기 진행(practice.state())을 진도에 옮긴다. 이번에 처음 끝난 과정 id를 돌려준다."""
    if state is None:
        return None
    now = now or now_iso()
    rec = progress.setdefault("courses", {}).setdefault(state["course"], {"finished": [], "complete": False})
    before = (list(rec["finished"]), rec["complete"], list(rec.get("helped", [])))
    for label in state.get("finished", []):
        if label not in rec["finished"]:
            rec["finished"].append(label)
    for label in state.get("helped", []):
        if label not in rec.setdefault("helped", []):
            rec["helped"].append(label)
    just_done = state.get("complete") and not rec["complete"]
    just_finished_run = bool(state.get("complete")) and not bool((progress.get("current") or {}).get("complete"))
    rec["complete"] = rec["complete"] or bool(state.get("complete"))
    if just_done or just_finished_run:
        progress.pop("pick", None)  # 과정이 방금 끝났으면 다음 미완료 단원으로 자연스럽게 넘어감
    cur = progress.get("current") or {}
    where = {"course": state["course"], "step_label": state.get("step_label"), "step_name": state.get("step_name"),
             "step": state.get("step"), "steps": state.get("steps"), "complete": bool(state.get("complete"))}
    if (cur.get("course"), cur.get("step_label"), cur.get("complete")) != (where["course"], where["step_label"], where["complete"]):
        progress["current"] = {**where, "since": now}
    if (list(rec["finished"]), rec["complete"], list(rec.get("helped", []))) != before or progress.get("last_active") is None:
        progress["last_active"] = now
    return state["course"] if just_done else None


def mark(progress: dict, unit_id: str, how: str, now: str | None = None) -> None:
    progress.setdefault("units", {})[unit_id] = {"at": now or now_iso(), "how": how}
    if progress.get("pick") == unit_id:
        progress.pop("pick", None)
    progress["last_active"] = now or now_iso()


def mark_self(progress: dict, unit_id: str, now: str | None = None) -> None:
    mark(progress, unit_id, "self", now)


def summary(cur: dict, progress: dict) -> dict:
    """강사에게 보낼 진도 파일 내용(학습자가 [진도 파일 저장]을 누르면 이것이 저장된다). 작업 내용·장면은 넣지 않는다."""
    nxt = next_unit(cur, progress)
    c = counts(cur, progress)
    return {"version": VERSION, "kind": "blender_tutor_progress", "id": progress.get("id") or "", "learner": progress.get("learner") or "이름 없음",
            "goal": progress.get("goal", "basic"), "goal_name": branch(cur, progress.get("goal", "basic"))["name"],
            "done": done_units(cur, progress), "helped": helped_units(cur, progress), "next": nxt["id"] if nxt else None,
            "base_done": c["F"][0], "base_total": c["F"][1], "path_done": c["path"][0], "path_total": c["path"][1],
            "current": progress.get("current"), "last_active": progress.get("last_active"), "saved_at": now_iso()}


def read_progress(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return new_progress()
    return {**new_progress(), **data}  # 옛 파일에 없는 칸(id 등)은 새로 채운다


def write_progress(path: Path, progress: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(progress, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def minutes_between(start: str | None, end: str) -> float | None:
    if not start:
        return None
    return (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds() / 60


def needs_help(record: dict, now: str) -> str | None:
    """강사 표의 한 줄 까닭(없으면 None). record는 summary()의 꼴."""
    away = minutes_between(record.get("last_active"), now)
    if away is not None and away > AWAY_DAYS * 24 * 60:
        return f"{int(away // (24 * 60))}일째 쉬는 중"
    cur = record.get("current") or {}
    stay = minutes_between(cur.get("since"), record.get("saved_at") or now)
    if cur and not cur.get("complete") and stay is not None and stay >= STUCK_MINUTES:
        return f"'{cur.get('step_name')}'에 {int(stay)}분째"
    return None
