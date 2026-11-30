"""outside_check.py가 찍은 Blender 화면 위에, 앱 코드(app/overlay.py)로 그린 표면을 제자리에 겹쳐 그린다.

    uv run python scripts/outside_compose.py runs/outside/<날짜>/<시각>

화면 없는 Qt(offscreen)로 Overlay를 만들어 그때 받은 화면 정보(view_*.json)를 넣고, 상태마다(보통 단계, 질문한 뒤,
전체 답, 힌트, 과정·커리큘럼, 접힘, 단계 끝 물음) 보이는 창을 모두 grab()해 그 창 자리에 붙인다. 결과: overlay_*.png
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ANSWER = ("포인터가 3D 화면 밖에 있으면 휠 끌기가 화면을 돌리지 않아요. 포인터를 3D 화면 가운데에 두고 다시 끌어 보세요.\n"
          "1. 마우스 포인터를 3D 화면 가운데로 옮기세요.\n2. 가운데 버튼(휠)을 누른 채로 끌어요.\n"
          "3. 노트북이면 Edit > Preferences > Input에서 Emulate 3 Button Mouse를 켜고 Alt + 왼쪽 버튼으로 끌어요.")
QUESTION = "화면이 안 돌아가요"


class FakeMailbox:
    def __init__(self):
        self.sent = []

    def send(self, command):
        self.sent.append(command)


def main(folder: Path) -> int:
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QPainter, QPixmap
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)
    from app import hud, overlay, screen
    app.setStyleSheet(hud.style_sheet(hud.load_fonts()))
    screen.front_pid = lambda platform=None: None
    screen.activate = lambda pid, platform=None: None

    def render(name: str, base: str, ov, extra=()):
        app.processEvents()
        ov.place()
        app.processEvents()
        canvas = QPixmap(str(folder / f"blender_{base}.png"))
        p = QPainter(canvas)
        for w in [ov.layer, ov.card, ov.ask_box, ov.dialog, ov.circle, *extra]:
            if w.isVisible():
                p.drawPixmap(QPoint(w.x(), w.y()), w.grab())
        p.end()
        canvas.save(str(folder / f"overlay_{name}.png"))
        print("saved", name)

    def fresh(base: str):
        ov = overlay.Overlay(FakeMailbox(), lambda q: None, lambda: None)
        ov.timer.stop()
        ov.take_view(json.loads((folder / f"view_{base}.json").read_text(encoding="utf-8")))
        return ov

    ov = fresh("1_step")
    render("1_step", "1_step", ov)
    ov.question, ov.answer = QUESTION, ""
    ov.ask(QUESTION)
    ov.show_answer(ANSWER)
    render("2_asked", "1_step", ov)

    ov.press("more")
    render("3_full_answer", "1_step", ov)
    ov.press("card_close")

    ov.press("detail")
    render("4_hint", "1_step", ov)
    ov.press("detail")
    ov.press("menu")
    render("5_menu", "1_step", ov)
    ov.press("card_close")
    ov.press("fold")
    render("6_folded", "1_step", ov)

    ov = fresh("2_check")
    render("7_check", "2_check", ov)

    # 정하지 않은 안: 전체 답을 힌트 카드 맨 위 '내 질문' 칸에
    hud.S.OPEN_SECTIONS = (*hud.S.OPEN_SECTIONS, "내 질문")
    ov = fresh("1_step")
    ov.question, ov.answer = QUESTION, ANSWER
    view = ov.view
    view["practice"]["detail"] = [["내 질문", [["text", "Q. " + QUESTION], *[["text", ln] for ln in ANSWER.splitlines()]]],
                                  *view["practice"]["detail"]]
    ov.shown_key = None
    ov.take_view(view)
    ov.dialog.show_answer(QUESTION, ANSWER)
    ov.press("detail")
    render("8_idea_hint_answer", "1_step", ov)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1])))
