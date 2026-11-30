"""Start the helper window: python -m app --config <add-on>/config.json (the add-on does this on F10)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG_NAME = "feedback.jsonl"


def load_env(path: Path) -> None:
    """KEY=VALUE lines from .env, for an app started by Blender or the Dock without the shell's environment."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and not key.startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def make_engine():
    from engine.answer import Engine
    return Engine()


def connect_overlay(window, overlay, on_quit=None, parent_pid: int | None = None):
    """The overlay draws the add-on's views and shows the chat window's answers in its dialog (two lines + [전체 ▸])."""
    from PySide6.QtCore import QTimer

    window.bridge.view_received.connect(overlay.take_view)
    if hasattr(window.bridge, "stage_changed"):
        window.bridge.stage_changed.connect(lambda turn, text: turn.from_overlay and overlay.show_stage(text))
    window.bridge.piece.connect(lambda turn, text: turn.from_overlay and overlay.show_answer(text, final=False))
    window.bridge.finished.connect(lambda turn: turn.from_overlay and overlay.show_answer(turn.answer, final=True))
    window.bridge.failed.connect(lambda turn, message: turn.from_overlay and overlay.show_answer(f"답을 만들지 못했어요. {message}", final=False))

    from PySide6.QtWidgets import QApplication

    from app import screen

    watched = {"pid": parent_pid}

    def corner():  # one circle: the overlay's over Blender, else the chat window's corner icon
        pid = (overlay.view["window"]["pid"] if overlay.view else None) or window.blender_pid or watched["pid"]
        if pid:
            watched["pid"] = pid
        if pid and not screen.alive(pid):
            overlay.corner_timer.stop()
            overlay.timer.stop()
            window._quitting = True
            overlay.hide_all()
            window.icon.hide()
            if hasattr(window, "hide"):
                window.hide()
            if hasattr(window, "pool"):
                window.pool.shutdown(wait=False, cancel_futures=True)
            if on_quit is not None:
                on_quit()
            else:
                QApplication.quit()  # the Blender it drew over has closed: the helper goes with it (11-30 user)
            return
        if overlay.active:
            window.icon.hide()
        elif not window.isVisible():
            window.icon.show()

    overlay.corner_timer = QTimer(interval=1000, timeout=corner)
    overlay.corner_timer.start()
    return overlay


def main() -> int:
    parser = argparse.ArgumentParser(description="Blender 첫걸음 도우미 창")
    parser.add_argument("--config", type=Path, required=True, help="config.json written by app.install")
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    load_env(ROOT / ".env")

    from PySide6.QtCore import QCoreApplication, Qt
    from PySide6.QtWidgets import QApplication

    from app import hud, macapi
    from app.chat import data_dir
    from app.overlay import Overlay
    from app.receiver import Mailbox, Pointer, start_receiver
    from app.window import Window

    # don't share the graphics card with Blender: widgets are drawn on the CPU (old app)
    QCoreApplication.setAttribute(Qt.AA_UseSoftwareOpenGL)
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)  # Esc / X hide to the corner icon
    macapi.hide_from_dock()  # Mac: no Dock icon or Cmd+Tab entry (old app)
    app.setStyleSheet(hud.style_sheet(hud.load_fonts()))
    pointer, mailbox = Pointer(), Mailbox()
    window = Window(make_engine, data_dir() / LOG_NAME, pointer)
    raw_pid = os.environ.get("BLENDER_TUTOR_PARENT_PID", "").strip()
    parent_pid = int(raw_pid) if raw_pid.isdigit() and int(raw_pid) > 0 else None

    def _quit_now() -> None:
        import threading
        # Daemon fallback in case a Qt/ObjC hook blocks event-loop exit after Blender terminates
        fallback = threading.Timer(1.5, os._exit, args=(0,))
        fallback.daemon = True
        fallback.start()
        QApplication.quit()

    window.overlay = connect_overlay(window, Overlay(mailbox, window.ask_soon, window.summon),
                                     on_quit=_quit_now, parent_pid=parent_pid)
    try:
        start_receiver(config["port"], config["token"], window.bridge.state_received.emit, pointer,
                       window.bridge.pointed.emit, mailbox, window.bridge.view_received.emit)
    except OSError as error:
        print(f"[도우미] 127.0.0.1:{config['port']}을 열 수 없어요(이미 켜져 있나요?): {error}", file=sys.stderr)
        return 1
    if not config.get("outside", True):
        window.summon()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
