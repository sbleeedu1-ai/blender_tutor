"""따라 하기 대화창을 진짜 Blender 창(Xvfb)에서 눌러 보고 화면을 찍는다.

    uv run python scripts/dialog_check.py   # 결과: runs/dialog/<날짜>/<시각>/(result.json, *.png)

단추(다음·자세히·접기·펼치기)를 마우스 사건으로 누르고, 대화창 밖을 누르면 Blender가 그대로 받는지(고른 것 풀림) 본다.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from practice_walk import SCREEN, install  # noqa: E402

from bench.run import blender_path  # noqa: E402

INSIDE = ROOT / "scripts" / "dialog_inside.py"


def main() -> int:
    out = ROOT / "runs" / "dialog" / time.strftime("%Y%m%d/%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    blender = blender_path()
    install(Path(tempfile.mkdtemp(prefix="dialog_user_")), blender)
    cmd = ["xvfb-run", "-a", "-s", f"-screen 0 {SCREEN}", blender, "--enable-event-simulate",
           "--python", str(INSIDE), "--", str(out)]
    with open(out / "blender.log", "w", encoding="utf-8") as log:
        subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, timeout=300, env={**os.environ, "WAYLAND_DISPLAY": "",
                                                                                 "BLENDER_TUTOR_PROGRESS": str(out / "progress.json")})
    result = json.loads((out / "result.json").read_text(encoding="utf-8")) if (out / "result.json").exists() else {}
    checks = result.get("checks", {})
    print(f"대화창: {sum(checks.values())}/{len(checks)} 통과 -> {out}")
    for name, ok in checks.items():
        print(("  ok  " if ok else "  실패 ") + name)
    return 0 if checks and all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
