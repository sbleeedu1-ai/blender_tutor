"""캐릭터 자리 확인판: 따라 하기 과정을 실제 Blender(Xvfb)에서 맞는 절차로 끝까지 하며, 주황 테두리가 있는
조작마다 앱이 받을 화면 정보를 저장하고, 앱 코드(app/overlay.py)로 대화창·테두리·캐릭터를 그 화면 위에 그려
9장씩 묶는다. 사람이 훑어보고, 점수가 낮거나 애매한 칸(테두리·대화창 가림, 3D 화면 밖, 경계에 붙음)은 목록으로 짚는다.

    uv run python scripts/pointer_sheet.py                # 모든 과정
    uv run python scripts/pointer_sheet.py sword shield
결과: runs/pointer_sheet/<날짜>/<시각>/sheet_NN.png, flagged.md (API 0원)
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import practice_walk as walk_mod  # noqa: E402

ASK_AT = 150  # 이 점수를 넘으면 사람이 꼭 볼 칸
CELL = (533, 300)  # 1600×900 화면을 1/3로
PER_SHEET = 9


def dump(path: Path) -> dict:
    return {"do": "operator", "op": "tutor.dump_view", "props": {"filepath": str(path)}}


def capture(course: str, out: Path) -> list[dict]:
    """맞는 절차를 돌며, 조작이 끝날 때마다(쉬는 틈 뒤) 화면 정보를 저장한다. 돌려주는 것: 저장한 것과 그때 화면 그림."""
    walk = json.loads((walk_mod.WALKS / f"{course}.json").read_text(encoding="utf-8"))
    actions, _ = walk_mod.right_actions(walk.get("course", course), walk)
    job, dumps = [], []
    for action in actions:
        job.append(action)
        if action == walk_mod.SETTLE:
            path = out / f"view_{len(dumps):03d}.json"
            dumps.append({"path": path, "at": len(job)})
            job.append(dump(path))
    result = walk_mod.run({"actions": job, "screens_each": True, "stop_on_error": False}, out, timeout=1200)
    steps = result.get("steps", [])
    found = []
    for d in dumps:
        if d["at"] < len(steps) and d["path"].exists() and steps[d["at"]].get("shot"):
            found.append({"view": json.loads(d["path"].read_text(encoding="utf-8")), "shot": out / steps[d["at"]]["shot"],
                          "course": course})
    if result.get("error"):
        print(f"{course}: {result['error']}")
    return found


def render(found: list[dict], out: Path) -> list[dict]:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv)
    from outside_compose import FakeMailbox

    from app import hud, overlay, screen
    app.setStyleSheet(hud.style_sheet(hud.load_fonts()))
    screen.front_pid = lambda platform=None: None
    screen.activate = lambda pid, platform=None: None

    cells, seen = [], set()
    for item in found:
        view, pv = item["view"], (item["view"] or {}).get("practice") or {}
        if not view or not view.get("highlights") or not pv.get("pointer"):
            continue
        key = (item["course"], pv.get("index"), tuple(pv.get("lines", [])), tuple(map(tuple, view["highlights"])))
        if key in seen:  # the same step and frames, captured twice
            continue
        seen.add(key)
        ov = overlay.Overlay(FakeMailbox(), lambda q: None, lambda: None)
        ov.timer.stop()
        ov.take_view(view)
        app.processEvents()
        ov.place()
        app.processEvents()
        canvas = QPixmap(str(item["shot"]))
        p = QPainter(canvas)
        for w in [ov.layer, ov.card, ov.ask_box, ov.dialog, ov.circle]:
            if w.isVisible():
                p.drawPixmap(QPoint(w.x(), w.y()), w.grab())
        p.end()
        choice = ov.layer.choice or {"score": 0, "why": []}
        n = len(cells) + 1
        name = f"{n:02d} {pv.get('name', '')} · {(pv.get('lines') or [''])[0][:28]}"
        small = canvas.scaled(*CELL, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        cells.append({"n": n, "name": name, "course": item["course"], "score": choice["score"],
                      "why": choice["why"], "pix": small})
        ov.hide_all()

    font = QFont(QApplication.font().family(), 11)
    for s in range(0, len(cells), PER_SHEET):
        chunk = cells[s:s + PER_SHEET]
        sheet = QPixmap(CELL[0] * 3 + 40, (CELL[1] + 28) * 3 + 40)
        sheet.fill(QColor("#1D1D1D"))
        p = QPainter(sheet)
        p.setFont(font)
        for i, c in enumerate(chunk):
            x, y = 10 + (i % 3) * (CELL[0] + 10), 10 + (i // 3) * (CELL[1] + 38)
            p.setPen(QColor("#FFA63D") if c["score"] > ASK_AT or c["why"] else QColor("#FFFFFF"))
            p.drawText(x, y + 16, c["name"] + (f"  [{c['score']:.0f}]" if c["why"] else ""))
            p.drawPixmap(x, y + 24, c["pix"])
        p.end()
        sheet.save(str(out / f"sheet_{s // PER_SHEET + 1:02d}.png"))
    return cells


def main(argv=None) -> int:
    courses = (argv if argv is not None else sys.argv[1:]) or sorted(p.stem for p in walk_mod.WALKS.glob("*.json"))
    out = ROOT / "runs" / "pointer_sheet" / time.strftime("%Y%m%d/%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    os.environ["BLENDER_TUTOR_SHEET"] = "1"
    os.environ["BLENDER_TUTOR_PROGRESS"] = str(out / "progress.json")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    walk_mod.install(Path(tempfile.mkdtemp(prefix="sheet_user_")), walk_mod.blender_path())
    found = []
    for course in courses:
        found += capture(course, out / course)
    cells = render(found, out)
    flagged = [c for c in cells if c["score"] > ASK_AT or c["why"]]
    lines = [f"# 캐릭터 자리 확인판 ({len(cells)}칸, 짚을 것 {len(flagged)}칸)", "",
             "| 칸 | 과정 | 점수 | 까닭 |", "|---|---|---|---|"]
    lines += [f"| {c['name']} | {c['course']} | {c['score']:.0f} | {', '.join(c['why'])} |" for c in flagged]
    (out / "flagged.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(out)
    print(f"{len(cells)} cells, {len(flagged)} flagged")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
