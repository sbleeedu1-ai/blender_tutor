"""바깥 도우미 앱이 Blender 위에 그리는 길을 진짜 Blender 창(Xvfb)에서 확인하고, 화면을 찍어 겹친 그림을 만든다.

    uv run python scripts/outside_check.py   # 결과: runs/outside/<날짜>/<시각>/(result.json, view_*.json, blender_*.png)

Blender 안에서 앱의 받는 쪽(app/receiver.py, 표준 라이브러리만)을 띄워, 애드온이 화면 정보를 보내고 명령을 받아
따라 하기를 넘기는지, 그동안 Blender 안 화면을 그리지 않는지, 앱이 끊기면 안 화면이 돌아오는지 본다.
겹친 그림은 scripts/outside_compose.py가 같은 폴더에 만든다(앱 코드로 그린 표면을 Blender 화면 위 제자리에).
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

INSIDE = ROOT / "scripts" / "outside_inside.py"


def main() -> int:
    out = ROOT / "runs" / "outside" / time.strftime("%Y%m%d/%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    blender = blender_path()
    install(Path(tempfile.mkdtemp(prefix="outside_user_")), blender)
    cmd = ["xvfb-run", "-a", "-s", f"-screen 0 {SCREEN}", blender, "--enable-event-simulate",
           "--python", str(INSIDE), "--", str(out), str(ROOT)]
    with open(out / "blender.log", "w", encoding="utf-8") as log:
        subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, timeout=300, env={**os.environ, "WAYLAND_DISPLAY": "",
                                                                                 "BLENDER_TUTOR_PROGRESS": str(out / "progress.json")})
    result = json.loads((out / "result.json").read_text(encoding="utf-8")) if (out / "result.json").exists() else {}
    checks = result.get("checks", {})
    print(f"바깥 앱: {sum(checks.values())}/{len(checks)} 통과 -> {out}")
    for name, ok in checks.items():
        print(("  ok  " if ok else "  실패 ") + name)
    for name, ms in result.get("timings", {}).items():
        print(f"  시간 {name}: {ms:.1f}")
    return 0 if checks and all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
