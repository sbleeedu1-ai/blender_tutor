"""따라 하기 연습 과정: 과정 파일 읽기, 감지·끝난 조건 판정, 진행(지금 단계·조작, 단계 끝 물음).

Blender 없이 돈다(bpy를 쓰지 않음). Blender 쪽(practice.py)이 0.2초마다 작업 상태 요약(snapshot)을 만들어
Progress.on_state에 넘긴다. 요약 꼴:

    {"mode": "OBJECT", "objects": 3, "selected": 1,
     "active": {"name", "scale": [x,y,z], "location": [x,y,z], "rotation": [x,y,z](도), "dimensions": [x,y,z], "shape": "원기둥" | None,
                "modifiers": ["BEVEL"], "material_slots": 2, "materials": 1, "materials_missing": 0,  # 칸 수, 서로 다른 재질 수, 빈 칸 수
                "face_materials": ["Material", "", ...] | None,                 # 면마다 재질 이름(빈 칸은 "")
                "touching": 1} | None,                                          # 닿거나 겹친 다른 메시 물체 수
     "faces_selected": 1 | None,          # 메시 편집 모드에서 면 고르기 방식일 때만
     "view": {"distance", "rotation": [w,x,y,z], "center": [x,y,z]} | None,
     "op_seq": 12, "last_op": "mesh.merge" | None,   # 사람이 한 조작의 차례 번호와 마지막 조작 이름
     "camera_view": False, "camera": [x,y,z,rx,ry,rz] | None,   # 카메라 눈으로 보나, 장면 카메라의 자리·방향
     "renders": 0, "light_energy": 1000.0,        # 켠 뒤 렌더한 횟수, 빛 세기 합
     "busy": False}                       # S·G·화면 끌기처럼 확정 전인 조작이 도는 중

조건은 [종류, 값] 짝이다. 감지 조건은 그 조작 안내를 시작한 때, 끝난 조건은 그 단계를 시작한 때의 요약과 견준다.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

COURSES = Path(__file__).resolve().parent / "courses"
COMMON = "common"
AXES = ("X", "Y", "Z")


# --- 조건 ----------------------------------------------------------------------------------

def _close(a: float, b: float, rel: float = 1e-3, abs_: float = 1e-3) -> bool:
    return math.isclose(a, b, rel_tol=rel, abs_tol=abs_)


def _axes(value) -> list[str]:
    return value if isinstance(value, list) else [value]


def _changed(field: str, how: str):
    """같은 활성 물체의 배율·위치가 그 방향들로 모두 커졌나(up)/작아졌나(down)/그대로인가(same)/달라졌나(any).

    다른 물체를 골라 값이 달라진 것은 치지 않는다. 얼마나 바뀌었는지는 보지 않는다(옛 과정에서 사람이 정한 것).
    """

    def rule(value, now: dict, base: dict) -> bool:
        a, b = now.get("active"), base.get("active")
        if a is None or b is None or a["name"] != b["name"]:
            return False
        for axis in _axes(value):
            i = AXES.index(axis)
            have, had = a[field][i], b[field][i]
            same = _close(have, had)
            if how == "same" and not same:
                return False
            if how != "same" and same:
                return False
            if how == "up" and have < had or how == "down" and have > had:
                return False
        return True

    return rule


def _view_rule(value, now: dict, base: dict) -> bool:
    """시점이 그 화면 조작처럼 바뀌었나. 휠은 거리만, 가운데 끌기는 각도만, Shift+가운데 끌기는 중심만 바꾼다."""
    v, w = now.get("view"), base.get("view")
    if v is None or w is None:
        return False
    dist_same = _close(v["distance"], w["distance"], 1e-4)
    center_same = all(_close(x, y, 1e-4) for x, y in zip(v["center"], w["center"], strict=True))
    rot_same = all(_close(x, y, 1e-4) for x, y in zip(v["rotation"], w["rotation"], strict=True))
    if value == "돌림":
        return not rot_same
    if value == "확대":
        return not dist_same and v["distance"] < w["distance"] and center_same
    if value == "축소":
        return not dist_same and v["distance"] > w["distance"] and center_same
    if value == "옮김":
        return not center_same
    if value == "전체":
        return not center_same and not dist_same
    raise ValueError(value)


def _active(rule):
    return lambda value, now, base: now.get("active") is not None and rule(value, now["active"])


def _same_object(rule):
    """기준 때와 같은 활성 물체에서만 본다(다른 물체를 골라 달라진 것은 치지 않음)."""
    def check(value, now, base):
        a, b = now.get("active"), base.get("active")
        return a is not None and b is not None and a["name"] == b["name"] and rule(value, a, b)
    return check


def _faces_moved(a: dict, b: dict) -> int:
    """이름 있는 재질에서 다른 재질로 바뀐 면 수(면을 늘리거나 지워 면 수가 달라졌으면 0).

    재질이 없던 면이 재질을 얻은 것은 치지 않는다: 빈 칸을 지우거나 첫 재질을 만들면 면들이 저절로 재질을 얻는데,
    사람이 Assign으로 옮긴 것이 아니다(11-26 클라우드 시험에서 단계 끝 물음이 일찍 뜸).
    """
    fa, fb = a.get("face_materials"), b.get("face_materials")
    if fa is None or fb is None or len(fa) != len(fb):
        return 0
    return sum(1 for now, was in zip(fa, fb, strict=True) if was and now != was)


def _ratio(value, active) -> bool:
    longest, second, _ = sorted(active["dimensions"], reverse=True)
    return longest > 0 and longest >= second * value


CONDITIONS = {
    "모드": lambda v, now, base: now["mode"] == v,
    # 안내를 시작한 뒤 새로 한 조작 가운데 마지막 것이 그것일 때만 맞는다(앞 조작 때 한 같은 조작은 치지 않음)
    # 값이 목록이면 그 가운데 하나(예: Ctrl + L과 L은 조작 이름이 달라도 같은 일)
    "방금 조작": lambda v, now, base: now["op_seq"] > base["op_seq"] and now["last_op"] in _axes(v),
    "물체 수 늘어남": lambda v, now, base: now["objects"] >= base["objects"] + v,
    "모디파이어": _active(lambda v, a: v in a["modifiers"]),
    "재질 슬롯 수": _active(lambda v, a: a["material_slots"] >= v),
    "배율": _active(lambda v, a: all(_close(h, w) for h, w in zip(a["scale"], v, strict=True))),
    "크기 비율": _active(_ratio),
    "배율 늘어남": _changed("scale", "up"),
    "배율 줄어듦": _changed("scale", "down"),
    "배율 그대로": _changed("scale", "same"),
    "위치 늘어남": _changed("location", "up"),
    "위치 줄어듦": _changed("location", "down"),
    "위치 바뀜": _changed("location", "any"),
    "회전 바뀜": _changed("rotation", "any"),  # R 다음 X처럼 한 축으로 돌렸나(조작 이름 transform.rotate에는 축이 없음)
    "회전 그대로": _changed("rotation", "same"),
    "고른 면 수": lambda v, now, base: now.get("faces_selected") == v,
    "고르기 방식": lambda v, now, base: now.get("select_mode") == v,  # 편집 모드의 점·선·면 고르기(1·2·3)
    # 재질 탭의 단추(−, New, Assign)는 조작 이름 대신 바뀐 결과로 본다: 다른 길로 해도 잡히고, 시험에서도 결과로 확인된다
    "새 물체 꼴": _active(lambda v, a: a.get("shape") == v),  # 원기둥 대신 정육면체를 더한 것을 치지 않음
    "고른 물체 수": lambda v, now, base: now["selected"] >= v,
    # 다른 메시 물체에 닿거나 겹친 수(둘레 상자로 어림). 너무 멀리 옮겨 떨어진 부품을 치지 않는다
    "닿음": _active(lambda v, a: a.get("touching", 0) >= v),
    "빈 칸 없음": _active(lambda v, a: a["materials_missing"] == 0),
    "재질 칸 줄어듦": _same_object(lambda v, a, b: a["material_slots"] <= b["material_slots"] - v),
    "재질 늘어남": _same_object(lambda v, a, b: a["materials"] >= b["materials"] + v),
    "면 재질 바뀜": _same_object(lambda v, a, b: _faces_moved(a, b) >= v),
    # 면들이 쓰는 이름 있는 재질의 가짓수. 단계 끝에 "두 색으로 나뉘었나"를 본다(단계 처음과 견주면 빈 칸에서 넘어온 면을 가리지 못함)
    "면 재질 종류": _active(lambda v, a: len({n for n in a.get("face_materials") or [] if n}) >= v),
    "화면": _view_rule,
    # 첫 사진 찍기: 카메라 보기·렌더(F12)는 조작 기록에 안 남아 결과로 본다
    "카메라 보기": lambda v, now, base: bool(now.get("camera_view")) == v,
    "카메라 움직임": lambda v, now, base: (now.get("camera") is not None and base.get("camera") is not None
                                    and any(not _close(a, b) for a, b in zip(now["camera"], base["camera"], strict=True))) == v,
    "빛 세기 바뀜": lambda v, now, base: (not _close(now.get("light_energy", 0), base.get("light_energy", 0))) == v,
    "렌더 늘어남": lambda v, now, base: now.get("renders", 0) >= base.get("renders", 0) + v,
    "고른 것 종류": _active(lambda v, a: a.get("type") == v),
}
VIEW_VALUES = ("돌림", "확대", "축소", "옮김", "전체")
SELECT_MODES = ("점", "선", "면")
SHAPES = ("정육면체", "원기둥", "구", "도넛")


def met(conditions: list, now: dict, base: dict) -> bool:
    return all(CONDITIONS[kind](value, now, base) for kind, value in conditions)


def condition_problem(kind: str, value) -> str | None:
    """과정 파일의 조건 하나가 맞는 꼴이 아니면 그 까닭(과정 파일 검사용)."""
    if kind not in CONDITIONS:
        return f"모르는 조건 종류 {kind!r}"
    if kind in ("배율 늘어남", "배율 줄어듦", "배율 그대로", "위치 늘어남", "위치 줄어듦", "위치 바뀜",
                "회전 바뀜", "회전 그대로"):
        axes = _axes(value)
        if not axes or any(a not in AXES for a in axes) or len(set(axes)) != len(axes):
            return f"{kind}: 방향은 X·Y·Z 가운데서 겹치지 않게 ({value!r})"
    elif kind == "새 물체 꼴" and value not in SHAPES:
        return f"새 물체 꼴: {SHAPES} 가운데 하나 ({value!r})"
    elif kind == "고르기 방식" and value not in SELECT_MODES:
        return f"고르기 방식: {SELECT_MODES} 가운데 하나 ({value!r})"
    elif kind == "화면" and value not in VIEW_VALUES:
        return f"화면: {VIEW_VALUES} 가운데 하나 ({value!r})"
    elif kind in ("카메라 보기", "카메라 움직임", "빛 세기 바뀜") and not isinstance(value, bool):
        return f"{kind}: 참/거짓 ({value!r})"
    elif kind == "고른 것 종류" and value not in ("MESH", "LIGHT", "CAMERA"):
        return f"고른 것 종류: MESH·LIGHT·CAMERA 가운데 하나 ({value!r})"
    elif kind in ("물체 수 늘어남", "재질 슬롯 수", "고른 면 수", "재질 칸 줄어듦", "재질 늘어남", "면 재질 바뀜", "면 재질 종류", "고른 물체 수", "빈 칸 없음", "닿음", "렌더 늘어남") and not (isinstance(value, int) and value >= 1):
        return f"{kind}: 1 이상의 정수 ({value!r})"
    elif kind == "배율" and not (isinstance(value, list) and len(value) == 3):
        return f"배율: 숫자 셋 ({value!r})"
    elif kind == "크기 비율" and not (isinstance(value, (int, float)) and value >= 1):
        return f"크기 비율: 1 이상 ({value!r})"
    elif kind in ("모드", "모디파이어") and not isinstance(value, str):
        return f"{kind}: 글자 ({value!r})"
    elif kind == "방금 조작" and not (isinstance(value, str) or isinstance(value, list) and value
                                    and all(isinstance(v, str) for v in value)):
        return f"{kind}: 글자나 글자 목록 ({value!r})"
    return None


DO_TYPES = ("MESH", "LIGHT", "CAMERA")


def do_problem(action) -> str | None:
    """'대신 해 주기' 동작 하나가 맞는 꼴이 아니면 그 까닭. 동작은 셋뿐이다(코드를 적어 넣지 못하게):
    {"op": "object.join", "props": {...}, "invoke": false} 조작 하나 / {"select_type": "LIGHT"} 그 종류 첫 물체 고르기 /
    {"times": 3, "prop": "data.energy"} 고른 물체의 숫자 칸을 몇 배로."""
    if not isinstance(action, dict):
        return f"동작은 사전 ({action!r})"
    if "op" in action:
        mod, _, name = str(action["op"]).partition(".")
        if not (mod.isidentifier() and name.isidentifier()):
            return f"op는 'object.join' 꼴 ({action['op']!r})"
        if set(action) - {"op", "props", "invoke"} or not isinstance(action.get("props", {}), dict):
            return f"op 동작의 칸은 op·props·invoke ({action!r})"
        return None
    if "select_type" in action:
        return None if action["select_type"] in DO_TYPES and len(action) == 1 else f"select_type: {DO_TYPES} ({action!r})"
    if "times" in action:
        parts = str(action.get("prop", "")).split(".")
        if set(action) != {"times", "prop"} or not all(x.isidentifier() and not x.startswith("_") for x in parts):
            return f"times 동작은 times·prop('data.energy' 꼴) ({action!r})"
        return None if isinstance(action["times"], (int, float)) and action["times"] > 0 else f"times는 양수 ({action!r})"
    return f"모르는 동작 {action!r}"


# --- 과정 ----------------------------------------------------------------------------------

USER_FOLDERS: list[Path] = []  # 사용자가 만든 과정(영상으로 만든 것 등)이 사는 곳. 애드온이 켜질 때 practice.py가 채운다


def _folders(folder: Path | None) -> list[Path]:
    return [folder] if folder is not None else [COURSES, *USER_FOLDERS]


def course_path(course_id: str, folder: Path | None = None) -> Path:
    for f in _folders(folder):
        if (f / f"{course_id}.json").exists():
            return f / f"{course_id}.json"
    raise FileNotFoundError(course_id)


def load_course(course_id: str, folder: Path | None = None) -> dict:
    """과정 하나(JSON). 'steps'는 공통 준비 단계까지 이어 붙인 평평한 목록이다."""
    course = json.loads(course_path(course_id, folder).read_text(encoding="utf-8"))
    steps = []
    for first in course.get("first", []):
        steps += load_course(first, folder)["steps"]
    for section in course["sections"]:
        for step in section["steps"]:
            steps.append({**step, "section": section["name"]})
    return {**course, "steps": steps}


def course_ids(folder: Path | None = None) -> list[str]:
    return sorted({p.stem for f in _folders(folder) if f.is_dir() for p in f.glob("*.json") if p.stem != COMMON})


# --- 진행 ----------------------------------------------------------------------------------

def _safe_int(value, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


ABSOLUTE_CONDITIONS = frozenset({
    "모드", "모디파이어", "재질 슬롯 수", "배율", "크기 비율",
    "고른 면 수", "고르기 방식", "새 물체 꼴", "고른 물체 수",
    "닿음", "빈 칸 없음", "면 재질 종류", "카메라 보기", "고른 것 종류",
})
GUARD_CONDITIONS = frozenset({"배율 그대로", "회전 그대로"})


def _view_revisit_ok(value: str, now: dict, base: dict) -> bool:
    """Revisit check for '화면': allow later pan/orbit without invalidating earlier zoom/orbit."""
    v, w = now.get("view"), base.get("view")
    if v is None or w is None:
        return False
    dist_same = _close(v["distance"], w["distance"], 1e-4)
    center_same = all(_close(x, y, 1e-4) for x, y in zip(v["center"], w["center"], strict=True))
    rot_same = all(_close(x, y, 1e-4) for x, y in zip(v["rotation"], w["rotation"], strict=True))
    if value == "돌림":
        return not rot_same
    if value == "확대":
        return not dist_same and v["distance"] < w["distance"]
    if value == "축소":
        return not dist_same and v["distance"] > w["distance"]
    if value == "옮김":
        return not center_same
    if value == "전체":
        return not center_same or not dist_same
    return False


def _met_revisit(
    conditions: list,
    snap: dict,
    orig_base: dict | None,
    now_base: dict,
    *,
    require_redo: bool = False,
    step_done: list | None = None,
    orig_step_base: dict | None = None,
    was_completed: bool = False,
    step_finished: bool = False,
) -> bool:
    """뒤로 간 단계·조작에서 실제 장면 조건이 충족되었는지 검사한다.
    - 같은 단계의 뒤 조작이 다른 축을 바꿀 수 있으므로('S Z' 뒤 'S X'·'S Y'), 축 잠금 보조 조건('배율 그대로'·'회전 그대로')은
      주 조건이 함께 있을 때 되돌아보기 검사에서 뺀다.
    - '방금 조작'은 처음 되돌아왔을 때(require_redo=False) 함께 있는 장면 상태 조건으로 판정하고,
      조건이 깨졌다가 다시 할 때(require_redo=True)는 새 조작(now_base)을 요구한다.
    - 파일을 다시 열어 orig_base가 없을 때는 절대 장면 조건(배율·모드·크기 비율·모디파이어 등)으로 확인한다."""
    if not conditions:
        return False
    primary = [c for c in conditions if c[0] not in GUARD_CONDITIONS] or list(conditions)
    if require_redo:
        for kind, value in primary:
            base = now_base if kind == "방금 조작" else (orig_base or now_base)
            if not CONDITIONS[kind](value, snap, base):
                return False
        return True

    state_conds = [c for c in primary if c[0] != "방금 조작"]
    if not state_conds:
        # Pure transient '방금 조작' op: verify step's scene-state done conditions if any, else rely on session completion
        done_state = [c for c in (step_done or []) if c[0] != "방금 조작"]
        if done_state:
            return _met_revisit(done_state, snap, orig_step_base, now_base, require_redo=False,
                                step_finished=step_finished)
        return was_completed

    has_relative = any(k not in ABSOLUTE_CONDITIONS for k, _ in state_conds)
    if orig_base is None and has_relative:
        # Restored from .blend without saved baselines: fall back to absolute conditions in this op or step_done
        abs_conds = [c for c in state_conds if c[0] in ABSOLUTE_CONDITIONS]
        if abs_conds:
            return all(CONDITIONS[k](v, snap, now_base) for k, v in abs_conds)
        done_abs = [c for c in (step_done or []) if c[0] in ABSOLUTE_CONDITIONS]
        if step_finished and done_abs:
            return all(CONDITIONS[k](v, snap, now_base) for k, v in done_abs)
        return False

    for kind, value in state_conds:
        base = orig_base or now_base
        if kind == "화면":
            if not _view_revisit_ok(value, snap, base):
                return False
        elif not CONDITIONS[kind](value, snap, base):
            return False
    return True


class Progress:
    """한 .blend 파일에서 한 과정을 따라 하는 진행.

    조작 차례(op)는 0..len(ops). len(ops)이면 조작 안내를 다 했고 끝난 조건을 본다. 조건이 맞으면 묻고(asking),
    사용자가 [네]를 누르면 다음 단계로 간다. [아직]이면 상태가 또 바뀌어 조건이 맞을 때 다시 묻는다.
    한 번의 상태로는 조작 하나만 넘긴다(같은 상태로 두 조작을 한꺼번에 넘기지 않게).
    """

    def __init__(self, course: dict, saved: dict | None = None):
        self.course = course
        self.steps = course["steps"]
        saved = saved if isinstance(saved, dict) else {}
        raw_step = max(0, _safe_int(saved.get("step", 0), 0))
        step_label = saved.get("step_label")
        step_changed = False
        if isinstance(step_label, str) and step_label:
            matched = next((i for i, s in enumerate(self.steps) if s["label"] == step_label), None)
            if matched is not None:
                self.index = matched
            else:
                self.index = min(raw_step, len(self.steps) - 1)
                step_changed = True
        else:
            self.index = min(raw_step, len(self.steps) - 1)
        max_op = len(self.steps[self.index]["ops"])
        raw_op = 0 if step_changed else max(0, _safe_int(saved.get("op", 0), 0))
        self.op = min(raw_op, max_op)
        finished = saved.get("finished", [])
        self.finished: list[str] = list(finished) if isinstance(finished, list) else []
        self.complete = bool(saved.get("complete", False)) and not step_changed
        helped = saved.get("helped", [])
        self.helped: list[str] = list(helped) if isinstance(helped, list) else []  # '대신 해 주기'를 쓴 단계 이름표(도움 3단의 셋째)
        self.asking = False
        self.revisiting = False   # [◀]로 뒤로 간 상태: 자동 넘김 없이 '이미 됐어요 ✓' / '됐어요 ✓'만 표시, [▶]로 넘어감
        self.already_met = False  # revisiting 동안 조건이 충족되었는지
        self.revisit_state = ""   # "" | "already"(이미 됐어요 ✓) | "done"(풀렸다가 다시 해냄: 됐어요 ✓)
        self._revisit_unmet = False
        self._furthest: tuple[int, int] = (self.index, self.op)  # 처음 밟는 새 단계/조작인지 판정용
        self.step_base: dict | None = None
        self.op_base: dict | None = None
        self._step_bases: dict[int, dict] = {}
        self._saved_bases: dict[tuple[int, int], dict] = {}
        self._completed_ops: set[tuple[int, int]] = set()
        self.latest: dict | None = None
        self._declined_at: dict | None = None
        self._recheck = False  # [다음]·단계 고르기로 옮긴 뒤 첫 상태: 이미 해 둔 것도 친다
        self.events: list[str] = []  # 사람이 읽는 기록(시험·디버그용): "op 2", "ask", "step 3" ...

    # 읽기
    @property
    def step(self) -> dict:
        return self.steps[self.index]

    @property
    def operation(self) -> dict | None:
        ops = self.step["ops"]
        return ops[self.op] if self.op < len(ops) else None

    def saved(self) -> dict:
        return {"course": self.course["id"], "step": self.index, "step_label": self.step["label"],
                "op": self.op, "finished": self.finished, "complete": self.complete, "helped": self.helped}

    def mark_helped(self) -> None:
        """지금 단계를 도우미가 대신 해 주었다고 적는다. 감지 없는 조작이면 다음으로 넘긴다(감지가 있으면 결과로 넘어감)."""
        if self.step["label"] not in self.helped:
            self.helped.append(self.step["label"])
        self.events.append(f"helped {self.index}.{self.op}")
        op = self.operation
        if op is not None and not op.get("detect"):
            self.next()

    def _asking_still_met(self, snap: dict) -> bool:
        """단계 끝 물음('됐나요?') 중에 Cmd+Z 등으로 장면 조건이 깨졌는지 재검사한다."""
        done = self.step.get("done") or []
        state_done = [c for c in done if c[0] != "방금 조작"]
        if state_done:
            return met(state_done, snap, self.step_base)
        if not done and self.step["ops"]:
            last_idx = len(self.step["ops"]) - 1
            last_detect = [c for c in (self.step["ops"][last_idx].get("detect") or []) if c[0] != "방금 조작"]
            if last_detect:
                base = self._saved_bases.get((self.index, last_idx), self.step_base)
                return met(last_detect, snap, base)
        return True

    def _rewind_for_unask(self, snap: dict) -> None:
        """조건이 깨져 물음을 거둘 때, 깨진 첫 감지 조작(없으면 마지막 조작) 안내로 되돌린다."""
        ops = self.step["ops"]
        for i, op in enumerate(ops):
            detect = [c for c in (op.get("detect") or []) if c[0] != "방금 조작"]
            if detect:
                base = self._saved_bases.get((self.index, i), self.step_base)
                if not met(detect, snap, base):
                    self.op = i
                    self.op_base = base
                    return
        self.op = max(0, len(ops) - 1)
        self.op_base = self._saved_bases.get((self.index, self.op), self.step_base)

    # 상태 받기
    def on_state(self, snap: dict) -> bool:
        """새 작업 상태. 화면에 보일 것이 바뀌었으면 참."""
        self.latest = snap
        if self.step_base is None:  # 막 켰거나 파일을 열었음: 지금 상태를 기준으로 삼는다
            self.step_base = self.op_base = snap
            self._step_bases.setdefault(self.index, snap)
            self._saved_bases.setdefault((self.index, self.op), snap)
            return True
        if snap.get("busy") or self.complete:
            return False
        if self.asking:
            if not self._asking_still_met(snap):
                self.asking = False
                self._declined_at = None
                self._rewind_for_unask(snap)
                self.events.append(f"unask {self.index}")
                return True
            return False
        op = self.operation
        if self.revisiting:
            # [◀]·[▶]로 지나간 단계·조작을 오갈 때는 자동 넘김 금지: 실제 장면 조건을 재검사해 맞으면 표시하고 [▶]를 기다린다
            step_done = self.step.get("done") or []
            step_finished = self.step["label"] in self.finished
            if op is not None and op.get("detect"):
                now_met = _met_revisit(
                    op["detect"], snap, self._saved_bases.get((self.index, self.op)), self.op_base,
                    require_redo=self._revisit_unmet, step_done=step_done,
                    orig_step_base=self._step_bases.get(self.index),
                    was_completed=(self.index, self.op) in self._completed_ops,
                    step_finished=step_finished,
                )
            elif step_done:
                now_met = _met_revisit(
                    step_done, snap, self._step_bases.get(self.index), self.step_base,
                    require_redo=self._revisit_unmet, step_finished=step_finished,
                )
            else:
                now_met = False
            if not now_met:
                if not self._revisit_unmet:
                    if self._saved_bases.get((self.index, self.op)) is None:
                        self.op_base = snap
                    if self._step_bases.get(self.index) is None:
                        self.step_base = snap
                self._revisit_unmet = True
                new_state = ""
            else:
                new_state = "done" if self._revisit_unmet else "already"
            if new_state != self.revisit_state:
                self.revisit_state = new_state
                self.already_met = bool(new_state)
                return True
            return False
        changed = False
        if op is not None:
            fresh = snap != self.op_base or self._recheck
            self._recheck = False
            if not fresh:
                return False
            self._saved_bases.setdefault((self.index, self.op), self.op_base)
            if op.get("detect"):
                if not met(op["detect"], snap, self.op_base):
                    return False
                self._completed_ops.add((self.index, self.op))
                self.op += 1
                self._furthest = max(self._furthest, (self.index, self.op))
                self.op_base = snap
                self._saved_bases.setdefault((self.index, self.op), snap)
                self.events.append(f"op {self.index}.{self.op}")
                changed = True
            elif not (self.step.get("done") and self._ends(snap)):
                return False  # 감지가 없는 조작은 [다음]을 기다린다
            else:  # 단계의 끝난 조건을 앞서 채웠다(예: 창 열기 차례에 내보내기까지 함): 남은 조작은 건너뛰고 묻는다
                self.asking = True
                self.events.append(f"ask {self.index}")
                return True
        if self.operation is None and self._ends(snap):
            self.asking = True
            self.events.append(f"ask {self.index}")
            changed = True
        return changed

    def _ends(self, snap: dict) -> bool:
        if self._declined_at is not None and snap == self._declined_at:
            return False
        return met(self.step.get("done", []), snap, self.step_base)

    # 사용자 누름
    def answer(self, yes: bool) -> None:
        """단계 끝 물음에 [네]/[아직]."""
        if not self.asking:
            return
        self.asking = False
        if yes:
            self._next_step()
        else:
            self._declined_at = self.latest
            self.events.append(f"declined {self.index}")

    def next(self) -> None:
        """[다음 ▶]: 지금 조작을 한 것으로 치고 넘어간다. 조작을 다 했으면(또는 마지막 조작을 넘기면) 다음 단계로."""
        if self.complete:
            return
        self.asking = False
        self.already_met = False
        self.revisit_state = ""
        self._revisit_unmet = False
        if self.op < len(self.step["ops"]) - 1:
            self.op += 1
            self.op_base = self.latest
            if (self.index, self.op) >= self._furthest:
                self._furthest = (self.index, self.op)
                self.revisiting = False
                self._recheck = True
            if not self.revisiting and self.latest is not None:
                self._saved_bases.setdefault((self.index, self.op), self.latest)
            self.events.append(f"skip {self.index}.{self.op}")
        else:
            self._next_step()

    def back(self) -> None:
        """[◀ 뒤로]: 앞 조작으로. 단계 첫 조작이면 앞 단계의 첫 조작으로. 뒤로 간 단계는 자동 넘김하지 않는다."""
        was_done = self.asking or self.complete
        self.asking = False
        self.complete = False
        self.already_met = False
        self.revisit_state = ""
        self._revisit_unmet = False
        if self.op > 0:
            self.op -= 1
            self.revisiting = True
            self.op_base = self.latest
            self._recheck = False
            return
        if self.index > 0:
            self.go_to(self.index - 1, revisit=True)
            return
        if was_done:
            self.revisiting = True
            self.op_base = self.latest
            self._recheck = False

    def go_to(self, index: int, *, revisit: bool = False) -> None:
        self.index = max(0, min(index, len(self.steps) - 1))
        self.op = 0
        self.asking = False
        self.complete = False
        self.already_met = False
        self.revisit_state = ""
        self._revisit_unmet = False
        self._declined_at = None
        self.step_base = self.op_base = self.latest
        self.revisiting = revisit
        if not revisit:
            if self.latest is not None:
                self._step_bases.setdefault(self.index, self.latest)
                self._saved_bases.setdefault((self.index, 0), self.latest)
            self._furthest = max(self._furthest, (self.index, self.op))
            self._recheck = True
        else:
            self._recheck = False
        self.events.append(f"step {self.index}")

    def _next_step(self) -> None:
        if self.step["label"] not in self.finished:
            self.finished.append(self.step["label"])
        if self.index == len(self.steps) - 1:
            self.complete = True
            self.revisiting = False
            self.already_met = False
            self.revisit_state = ""
            self._revisit_unmet = False
            self.events.append("complete")
            return
        nxt = self.index + 1
        still_revisiting = self.revisiting and (nxt, 0) < self._furthest
        self.go_to(nxt, revisit=still_revisiting)
