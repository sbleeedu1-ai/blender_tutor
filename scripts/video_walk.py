"""영상으로 만든 과정을 진짜 Blender 5.2 창(가상 화면)에서 따라 해 본다.

    uv run python scripts/video_walk.py 자막.txt --url https://www.youtube.com/watch?v=... --title "영상 제목"

자막 파일은 영상의 '스크립트 표시' 글을 복사해 둔 것이다(저장소에 넣지 않는다, runs/나 임시 폴더에 둔다).
애드온의 [복사한 자막으로 과정 만들기]를 자막을 넣어 부르고, 감지가 있는 조작은 그 조작을 사람처럼 하고(키·메뉴),
감지가 없는 조작은 [다음]을 누른다. 감지 있는 조작마다 그 조작에서 넘어갔는지 본다(practice_walk.py와 같은 판정).
돈 들지 않음(API 없음). 결과: runs/practice/<날짜>/<시각>_<과정>/summary.json
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "addon" / "blender_tutor"))
sys.path.insert(0, str(ROOT / "scripts"))
import practice_walk as pw  # noqa: E402
import video_course as vc  # noqa: E402

AXIS_KEYS = {"X": "X", "Y": "Y", "Z": "Z"}
_view_turn = {"i": 0}
_mode = {"edit": False}  # 따라 하는 동안의 모드(Tab을 두 번 눌러 도로 나오지 않게)


def actions_for(op: dict) -> list[dict]:
    """감지 있는 조작을 사람이 하듯이(규칙마다 한 가지 길). 감지 없는 조작은 [다음]."""
    rule, detect = op["rule"], op["detect"]
    if not detect:
        return [pw.move("next")]
    kind, value = detect[0]
    if rule == "view-zoom":
        return [{"do": "key", "keys": "WHEELUPMOUSE"}]
    if rule == "view-orbit":
        return [{"do": "key", "keys": "NUM4"}]
    if rule == "view-pan":
        return [{"do": "key", "keys": "Ctrl+NUM4"}]
    if rule == "view-axis":
        _view_turn["i"] += 1
        return [{"do": "key", "keys": ("NUM1", "NUM3", "NUM7")[_view_turn["i"] % 3]}]
    if rule == "add-sphere":
        return [{"do": "menu", "path": "Add > Mesh > UV Sphere"}]
    if rule == "add-cylinder":
        return [{"do": "menu", "path": "Add > Mesh > Cylinder"}]
    if rule == "duplicate":
        return [{"do": "key", "keys": "Shift+D"}, {"do": "key", "keys": "ENTER"}]
    if rule == "add-mesh":
        return [{"do": "menu", "path": "Add > Mesh > Monkey"}]
    if rule == "select-box":
        return [{"do": "key", "keys": "A"}]
    if rule in ("move", "rotate", "scale"):
        key = {"move": "G", "rotate": "R", "scale": "S"}[rule]
        axis = value if kind in ("위치 바뀜", "회전 바뀜", "배율 늘어남") else "X"
        amount = {"move": "1", "rotate": "30", "scale": "1.5"}[rule]
        return [{"do": "key", "keys": f"{key} {AXIS_KEYS[axis]}"}, {"do": "type", "text": amount}, {"do": "key", "keys": "ENTER"}]
    simple = {"edit-mode": [{"do": "key", "keys": "TAB"}], "object-mode": [{"do": "key", "keys": "TAB"}],
              "select-all": [{"do": "key", "keys": "A"}], "deselect-all": [{"do": "key", "keys": "Alt+A"}],
              "select-vert": [{"do": "key", "keys": "1"}], "select-edge": [{"do": "key", "keys": "2"}],
              "select-face": [{"do": "key", "keys": "3"}],
              "uv-unwrap": [{"do": "menu", "path": "UV > Unwrap"}], "triangulate": [{"do": "key", "keys": "Ctrl+T"}],
              # 영상은 그 앞에서 점 하나를 눌러 고르는데(감지 없는 말), 여기서는 모두 골라 대신한다
              "cursor-to-selected": [{"do": "key", "keys": "A"}, {"do": "menu", "path": "Mesh > Snap > Cursor to Selected"}],
              "origin-set": [{"do": "menu", "path": "Object > Set Origin > Origin to 3D Cursor"}],
              "mod-triangulate": [{"do": "operator", "op": "object.modifier_add", "props": {"type": "TRIANGULATE"}}],
              "mod-subsurf": [{"do": "key", "keys": "Ctrl+1"}],
              "shade-smooth": [{"do": "menu", "path": "Object > Shade Smooth"}],
              "apply-scale": [{"do": "menu", "path": "Object > Apply > Scale"}],
              "join": [{"do": "key", "keys": "Ctrl+J"}],
              "material-new": [{"do": "operator", "op": "object.material_slot_add", "props": {}},
                               {"do": "operator", "op": "material.new", "props": {}}],
              "export-gltf": [{"do": "operator", "op": "export_scene.gltf",
                               "props": {"filepath": "walk.glb", "export_format": "GLB"}}]}
    if rule in ("edit-mode", "object-mode"):  # 이미 그 모드면 사람은 Tab을 누르지 않는다(감지는 바로 맞음)
        want = rule == "edit-mode"
        if _mode["edit"] == want:
            return [pw.SETTLE]
        _mode["edit"] = want
    if rule in simple:
        return simple[rule]
    raise SystemExit(f"이 시험에는 아직 '{rule}' 조작의 동작이 없어요(scripts/video_walk.py actions_for에 더하기)")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("transcript", type=Path)
    parser.add_argument("--url", required=True)
    parser.add_argument("--title", default="")
    args = parser.parse_args(argv)
    text = args.transcript.read_text(encoding="utf-8")
    made = vc.build_course(args.url, text, args.title)
    steps = made["sections"][0]["steps"]
    walk = {"course": made["id"], "steps": [{"label": s["label"], "ops": [actions_for(o) for o in s["ops"]]} for s in steps]}
    actions, expected = pw.right_actions(made["id"], walk)
    make = {"do": "operator", "op": "tutor.practice_from_video", "props": {"url": args.url, "title": args.title, "transcript": text}}
    actions = [make, pw.SETTLE, *actions]

    stamp = time.strftime("%Y%m%d/%H%M%S")
    out = ROOT / "runs" / "practice" / f"{stamp}_{made['id']}"
    pw.install(Path(tempfile.mkdtemp(prefix="walk_user_")), pw.blender_path())
    started = time.time()
    result = pw.run({"actions": actions, "probe": pw.PROBE, "screens_each": True}, out / "right", timeout=900)
    state = result.get("probe") or {}
    got = pw.split_events(state.get("events", []), len(steps))
    failed = next((s for s in result.get("steps", []) if not s["ok"]), None)
    summary = {"course": made["id"], "summary": made["summary"], "error": result.get("error"),
               "failed_action": failed and {"i": failed["i"], "error": failed.get("error")},
               "complete": state.get("complete"), "seconds": round(time.time() - started), "right": []}
    for i, step in enumerate(steps):
        summary["right"].append({"label": step["label"], "name": step["name"], "ok": pw.matches(got[i], expected[i], i),
                                 "want": expected[i], "got": got[i]})
    summary["right_passed"] = sum(r["ok"] for r in summary["right"])
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{made['id']}: {made['summary']}\n맞는 절차 {summary['right_passed']}/{len(steps)}단계 (완성 {summary['complete']}) -> {out}")
    return 0 if summary["right_passed"] == len(steps) else 1


if __name__ == "__main__":
    sys.exit(main())
