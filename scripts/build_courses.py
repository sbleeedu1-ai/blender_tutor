"""연습 과정 원본(content/courses/*.yaml)을 검사해 애드온이 읽는 JSON(addon/blender_tutor/courses/)으로 옮긴다.

Blender의 파이썬에는 YAML 읽기가 없어 애드온은 JSON을 읽는다. 원본을 고치면 다시 실행한다:
    uv run python scripts/build_courses.py          # 옮기기
    uv run python scripts/build_courses.py --check  # 옮긴 것이 원본과 같은지만(시험이 부름)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "content" / "courses"
TARGET = ROOT / "addon" / "blender_tutor" / "courses"
sys.path.insert(0, str(ROOT / "addon" / "blender_tutor"))
from course import condition_problem, do_problem  # noqa: E402  (bpy 없이 도는 파일)

COURSE_KEYS = {"이름표": "id", "이름": "name", "한 줄 설명": "summary", "난이도": "level", "마지막 결과": "result",
               "비슷한 말": "aliases", "먼저 할 것": "first", "커리큘럼 단계": "stage", "구간": "sections"}
STEP_KEYS = {"이름표": "label", "이름": "name", "목표 모양": "goal", "참고 치수": "sizes", "쉬운 설명": "explain",
             "조작": "ops", "먼저 볼 소제목": "links", "자주 막히는 곳": "hints", "끝난 조건": "done", "확인 안내": "check_note"}
OP_KEYS = {"설명": "what", "메뉴": "menu", "단축키": "keys", "안내": "say", "지시": "short", "왜": "why", "감지": "detect", "대신": "do"}
SHORT_MAX = 74  # 대화창 지시 글자 수 한도([[ ]] 뺀 수). 두 줄(한 줄 한글 약 40자, 공백 포함) 안에 끝나게(UX 2차 평가 4)


def _plain(text: str) -> str:
    return text.replace("[[", "").replace("]]", "")


def _rename(data: dict, keys: dict, where: str) -> dict:
    unknown = set(data) - set(keys)
    if unknown:
        raise ValueError(f"{where}: 모르는 칸 {sorted(unknown)}")
    return {keys[k]: v for k, v in data.items()}


def _conditions(items: list, where: str) -> list:
    out = []
    for item in items:
        (kind, value), = item.items()
        problem = condition_problem(kind, value)
        if problem:
            raise ValueError(f"{where}: {problem}")
        out.append([kind, value])
    return out


def convert(path: Path) -> dict:
    course = _rename(yaml.safe_load(path.read_text(encoding="utf-8")), COURSE_KEYS, path.name)
    if "first" in course:
        course["first"] = [Path(course["first"]).stem.lstrip("_")]
    labels = set()
    sections = []
    for section in course["sections"]:
        steps = []
        for raw in section["단계"]:
            step = _rename(raw, STEP_KEYS, f"{path.name} 단계")
            where = f"{path.name} {step['label']}"
            if step["label"] in labels:
                raise ValueError(f"{where}: 이름표가 겹침")
            labels.add(step["label"])
            step["ops"] = [_rename(op, OP_KEYS, where) for op in step["ops"]]
            for op in step["ops"]:
                if not op.get("say"):
                    raise ValueError(f"{where}: 안내 없는 조작 {op.get('what')!r}")
                shown = op.get("short") or op["say"]
                if len(_plain(shown)) > SHORT_MAX:
                    raise ValueError(f"{where}: 대화창 글이 {len(_plain(shown))}자({SHORT_MAX}자까지). 짧은 '지시'를 더함 {op.get('what')!r}")
                if not _plain(shown).rstrip().endswith(("요.", "요", "요!", "요?")):
                    raise ValueError(f"{where}: 대화창 글은 동사로 끝냄 {op.get('what')!r}")
                op["detect"] = _conditions(op.get("detect", []), where)
                for action in op.get("do", []):
                    problem = do_problem(action)
                    if problem:
                        raise ValueError(f"{where}: 대신 해 주기 {problem}")
            step["done"] = _conditions(step.get("done", []), where)
            step["explain"] = step.get("explain", "").strip()
            steps.append(step)
        sections.append({"name": section["이름"], "steps": steps})
    course["sections"] = sections
    return course


def build() -> dict[str, str]:
    return {f"{p.stem}.json": json.dumps(convert(p), ensure_ascii=False, indent=1) + "\n"
            for p in sorted(SOURCE.glob("*.yaml"))}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    built = build()
    if args.check:
        stale = [n for n, text in built.items() if not (TARGET / n).exists() or (TARGET / n).read_text(encoding="utf-8") != text]
        extra = sorted({p.name for p in TARGET.glob("*.json")} - set(built))
        if stale or extra:
            print(f"다시 옮겨야 함: {stale} 남은 파일: {extra}")
            return 1
        return 0
    TARGET.mkdir(parents=True, exist_ok=True)
    for name, text in built.items():
        (TARGET / name).write_text(text, encoding="utf-8")
    print(f"{len(built)}개 과정을 옮겼어요: {', '.join(built)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
