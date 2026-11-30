"""따라 하기 검사: 가상 화면(Xvfb)의 진짜 Blender 5.2 창에서 연습 과정을 사람처럼 따라 해 본다.

    uv run python scripts/practice_walk.py sword            # 검 과정(맞는 절차 + 단계마다 틀린 절차)
    uv run python scripts/practice_walk.py shield --right-only

키·마우스는 검수대 드라이버(bench/blender/driver.py, 고치지 않고 그대로 씀)가 창 사건으로 보낸다.
절차는 content/courses/walk/<과정>.json:
    {"steps": [{"label": "blade-stretch",
                "ops": [[동작...], [동작...]],          # 조작마다 맞는 동작(드라이버 꼴). 감지 없는 조작은 [다음]을 누른다
                "wrong": [{"at": 1, "why": "...", "actions": [동작...]}]}]}
맞는 절차: 한 Blender에서 처음부터 끝까지. 조작마다 감지되어 넘어가고, 단계 끝에 물음이 떠 [네]를 누른다.
           단계를 시작할 때마다 .blend로 저장해 둔다(틀린 절차가 그 파일에서 시작하고, 파일별 이어하기도 함께 본다).
틀린 절차: 그 단계 파일을 열어(진행이 되살아나야 함) 앞 조작 at개를 맞게 한 뒤 틀린 동작을 하고, 그 조작에 머무는지 본다.
결과: runs/practice/<날짜>/<시각>_<과정>/summary.json
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.install import MODULE, copy_addon, enable  # noqa: E402
from bench.run import blender_path  # noqa: E402

DRIVER = ROOT / "bench" / "blender" / "driver.py"
WALKS = ROOT / "content" / "courses" / "walk"
SCREEN = "1600x900x24"
PROBE = f"__import__({MODULE + '.practice'!r}, fromlist=['state']).state()"
SETTLE = {"do": "wait", "settle": 12}  # 사람이 다음 조작까지 쉬는 틈(감지는 0.2초마다)


def move(action: str) -> dict:
    return {"do": "operator", "op": "tutor.practice_move", "props": {"action": action}}


def install(user_dir: Path, blender: str) -> None:
    os.environ["BLENDER_USER_RESOURCES"] = str(user_dir)
    copy_addon(user_dir / "extensions" / "user_default")
    enable(blender)


def run(job: dict, out: Path, scene: Path | None = None, timeout: float = 600) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    job = {"verify_menus": False, "stop_on_error": True, **job, "out": str(out)}
    (out / "job.json").write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
    cmd = [blender_path(), "--enable-event-simulate"]
    if scene:
        work = Path(tempfile.mkdtemp(prefix="walk_")) / scene.name
        shutil.copy2(scene, work)
        cmd.append(str(work))
    cmd += ["--python", str(DRIVER), "--", str(out / "job.json")]
    full = ["xvfb-run", "-a", "-s", f"-screen 0 {SCREEN}"] + cmd
    with open(out / "blender.log", "w", encoding="utf-8") as log:
        proc = subprocess.Popen(full, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
                                env={**os.environ, "WAYLAND_DISPLAY": ""})
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
    result_file = out / "result.json"
    if not result_file.exists():
        return {"error": f"Blender ended without a result (exit {proc.returncode})", "steps": []}
    return json.loads(result_file.read_text(encoding="utf-8"))


def right_actions(course: str, walk: dict) -> tuple[list[dict], list[list[str]]]:
    """맞는 절차 전체와, 단계마다 나와야 할 진행 기록(events)."""
    actions = [{"do": "operator", "op": "tutor.practice_start", "props": {"course": course}}, SETTLE]
    expected = []
    for i, step in enumerate(walk["steps"]):
        actions.append({"do": "operator", "op": "wm.save_as_mainfile",
                        "props": {"filepath": f"step_{i:02d}.blend", "copy": True}})
        want = []
        for j, op_actions in enumerate(step["ops"]):
            actions += [*op_actions, SETTLE]
            last_step = i == len(walk["steps"]) - 1
            if op_actions and op_actions[-1] == move("next"):
                if j + 1 < len(step["ops"]):
                    want.append(f"skip {i}.{j + 1}")
                else:
                    want.append("complete" if last_step else f"step {i + 1}")
            else:
                want.append(f"op {i}.{j + 1}")
        if not want or not (want[-1].startswith("step") or want[-1] == "complete"):
            want.append(f"ask {i}")
            actions += [move("yes"), SETTLE]
            want.append("complete" if i == len(walk["steps"]) - 1 else f"step {i + 1}")
        expected.append(want)
    return actions, expected


def matches(got: list[str], want: list[str], i: int) -> bool:
    """단계를 [다음]으로 끝내는 절차면, 마지막 감지 없는 조작 중에 끝난 조건이 채워져 먼저 묻는 것도 맞다(Progress.on_state)."""
    if got == want:
        return True
    ends_by_next = want and want[-1].startswith(("step", "complete")) and f"ask {i}" not in want
    return bool(ends_by_next) and got == [*want[:-1], f"ask {i}", want[-1]]


def split_events(events: list[str], steps: int) -> list[list[str]]:
    """진행 기록을 단계별로 나눈다(단계 i의 기록은 'step i' 다음부터 'step i+1'까지)."""
    out = [[] for _ in range(steps)]
    i = 0
    for e in events:
        out[min(i, steps - 1)].append(e)
        if e.startswith("step "):
            i = int(e.split()[1])
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("course")
    parser.add_argument("--right-only", action="store_true")
    parser.add_argument("--only", help="이 단계 이름표의 틀린 절차만")
    args = parser.parse_args(argv)
    walk = json.loads((WALKS / f"{args.course}.json").read_text(encoding="utf-8"))
    stamp = time.strftime("%Y%m%d/%H%M%S")
    out = ROOT / "runs" / "practice" / f"{stamp}_{args.course}"
    blender = blender_path()
    install(Path(tempfile.mkdtemp(prefix="walk_user_")), blender)
    started = time.time()

    actions, expected = right_actions(walk.get("course", args.course), walk)
    result = run({"actions": actions, "probe": PROBE, "screens_each": True}, out / "right")
    state = result.get("probe") or {}
    got = split_events(state.get("events", []), len(walk["steps"]))
    failed_action = next((s for s in result.get("steps", []) if not s["ok"]), None)
    summary = {"course": args.course, "right": [], "wrong": [], "error": result.get("error"),
               "failed_action": failed_action and {"i": failed_action["i"], "error": failed_action.get("error")},
               "complete": state.get("complete"), "last_export": state.get("last_export")}
    for i, step in enumerate(walk["steps"]):
        summary["right"].append({"label": step["label"], "ok": matches(got[i], expected[i], i), "want": expected[i], "got": got[i]})

    if not args.right_only:
        for i, step in enumerate(walk["steps"]):
            if args.only and step["label"] != args.only:
                continue
            scene = out / "right" / f"step_{i:02d}.blend"
            for k, wrong in enumerate(step.get("wrong", [])):
                at = wrong["at"]
                acts = [a for op in step["ops"][:at] for a in [*op, SETTLE]] + [*wrong["actions"], SETTLE, SETTLE]
                res = run({"actions": acts, "probe": PROBE, "screens": True}, out / f"wrong_{i:02d}_{k}", scene)
                st = res.get("probe") or {}
                bad_action = next((s for s in res.get("steps", []) if not s["ok"]), None)
                resumed = st.get("step") == i + 1
                held = st.get("step") == i + 1 and st.get("op") == at and not st.get("asking")
                summary["wrong"].append({"label": step["label"], "at": at, "why": wrong["why"], "ok": resumed and held,
                                         "resumed": resumed, "state": {k2: st.get(k2) for k2 in ("step", "op", "asking")},
                                         "events": st.get("events"), "error": res.get("error"),
                                         "failed_action": bad_action and bad_action.get("error")})
    summary["seconds"] = round(time.time() - started)
    summary["right_passed"] = sum(r["ok"] for r in summary["right"])
    summary["wrong_passed"] = sum(w["ok"] for w in summary["wrong"])
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{args.course}: 맞는 절차 {summary['right_passed']}/{len(summary['right'])}단계, "
          f"틀린 절차 {summary['wrong_passed']}/{len(summary['wrong'])}건 (완성 {summary['complete']}) -> {out}")
    return 0 if summary["right_passed"] == len(summary["right"]) and summary["wrong_passed"] == len(summary["wrong"]) else 1


if __name__ == "__main__":
    sys.exit(main())
