"""단원 끝 작품 검사: 장면을 재서 항목마다 통과·못 통과와 까닭을 보인다. Blender 없이 돈다.

점수 하나로 뭉치지 않고 항목으로 보인다("통과 4/5 · 이름이 'Cube.001'로 남음"). 어디를 고칠지 보여야
다시 해 볼 수 있기 때문이다(09 초안 4-5). 장면 사실(facts)은 curriculum.py가 bpy로 모아 넘긴다:

    {"meshes": [{"name", "scale": [x,y,z], "slots": 2, "empty_slots": 0, "uv": True,
                 "open_edges": 0, "tris": 120}],
     "lights": 1, "camera": True, "camera_view": True, "rendered": True, "saved": True}

항목은 curriculum.json 단원의 "review": [[종류, 값], ...]이다. 값이 필요 없는 종류는 null.
"""

from __future__ import annotations

import math
import re

DEFAULT_NAMES = ("Cube", "Cylinder", "Sphere", "Icosphere", "Plane", "Torus", "Cone", "Circle", "Suzanne", "Grid", "Mesh")
_SUFFIX = re.compile(r"\.\d{3,}$")


def _default_name(name: str) -> bool:
    return _SUFFIX.sub("", name) in DEFAULT_NAMES or " " in name


def _first(names: list[str]) -> str:
    return f"'{names[0]}'" + (f" 외 {len(names) - 1}개" if len(names) > 1 else "")


def _names(_v, f):
    bad = [m["name"] for m in f["meshes"] if _default_name(m["name"])]
    return not bad, "물체 이름이 뜻을 말한다(Cube.001 아님)", f"{_first(bad)} 이름을 바꿔 주세요(F2)" if bad else ""


def _scale(_v, f):
    bad = [m["name"] for m in f["meshes"] if not all(math.isclose(s, 1, abs_tol=1e-4) for s in m["scale"])]
    return not bad, "배율을 적용했다(1, 1, 1)", f"{_first(bad)}: Ctrl + A > Scale" if bad else ""


def _materials(_v, f):
    bad = [m["name"] for m in f["meshes"] if m["slots"] == 0 or m["empty_slots"] > 0]
    return not bad, "모든 물체에 재질이 있다", f"{_first(bad)}에 재질이 없거나 빈 칸이 있어요" if bad else ""


def _closed(_v, f):
    bad = [m for m in f["meshes"] if m["open_edges"] > 0]
    detail = f"'{bad[0]['name']}'에 열린 가장자리 {bad[0]['open_edges']}개" if bad else ""
    return not bad, "열린 가장자리가 없다(출력해도 새지 않음)", detail


def _count(v, f):
    n = len(f["meshes"])
    return n >= v, f"물체가 {v}개 이상이다", f"지금 {n}개" if n < v else ""


def _saved(_v, f):
    return f["saved"], "파일을 저장했다", "" if f["saved"] else "Ctrl + S로 저장해 주세요"


def _camera(_v, f):
    return f["camera"], "카메라가 있다", "" if f["camera"] else "Shift + A > Camera"


def _camera_view(_v, f):
    return f["camera_view"], "카메라 보기로 화면을 맞췄다", "" if f["camera_view"] else "넘버패드 0(또는 View > Cameras > Active Camera)"


def _rendered(_v, f):
    return f["rendered"], "렌더를 한 번 했다", "" if f["rendered"] else "F12로 렌더해 보세요"


def _lights(v, f):
    return f["lights"] >= v, f"빛이 {v}개 이상이다", f"지금 {f['lights']}개" if f["lights"] < v else ""


def _tris(v, f):
    n = sum(m["tris"] for m in f["meshes"])
    return n <= v, f"삼각형이 {v:,}개 이하다", f"지금 {n:,}개" if n > v else ""


def _uv(_v, f):
    bad = [m["name"] for m in f["meshes"] if not m["uv"]]
    return not bad, "모든 물체에 UV가 있다", f"{_first(bad)}에 UV가 없어요" if bad else ""


ITEMS = {"이름": _names, "배율 적용": _scale, "재질": _materials, "닫힌 면": _closed, "물체 수": _count, "저장": _saved,
         "카메라": _camera, "카메라 보기": _camera_view, "렌더": _rendered, "빛 수": _lights, "삼각형 상한": _tris, "UV": _uv}
NEEDS_NUMBER = ("물체 수", "빛 수", "삼각형 상한")


def item_problem(kind: str, value) -> str | None:
    if kind not in ITEMS:
        return f"모르는 검사 종류 {kind!r}"
    if kind in NEEDS_NUMBER and not (isinstance(value, int) and value >= 1):
        return f"{kind}: 1 이상의 정수 ({value!r})"
    if kind not in NEEDS_NUMBER and value is not None:
        return f"{kind}: 값은 null ({value!r})"
    return None


def review(items: list, facts: dict) -> list[dict]:
    """항목마다 {"ok", "text", "detail"}. 메시가 하나도 없으면 메시를 보는 항목은 못 통과로 친다."""
    out = []
    for kind, value in items:
        ok, text, detail = ITEMS[kind](value, facts)
        if not facts["meshes"] and kind in ("이름", "배율 적용", "재질", "닫힌 면", "UV", "삼각형 상한"):
            ok, detail = False, "장면에 메시 물체가 없어요"
        out.append({"ok": bool(ok), "text": text, "detail": detail})
    return out


def headline(results: list[dict]) -> str:
    """"통과 4/5 · 이름을 바꿔 주세요"처럼 한 줄."""
    passed = sum(r["ok"] for r in results)
    first = next((r for r in results if not r["ok"]), None)
    tail = f" · {first['detail'] or first['text']}" if first else ""
    return f"통과 {passed}/{len(results)}{tail}"
