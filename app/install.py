"""Install the add-on into Blender 5.2: uv run python -m app.install [--blender PATH]

Copies addon/blender_tutor into the user's extensions folder (user_default repository), writes config.json
(port, token, how to start this app) next to it, and enables it by running Blender in the background.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "addon" / "blender_tutor"
MODULE = "bl_ext.user_default.blender_tutor"
PORT = 47321
VERSION = "5.2"

ENABLE = f"""
import sys, bpy
bpy.ops.extensions.repo_refresh_all()
bpy.ops.preferences.addon_enable(module={MODULE!r})
if {MODULE!r} not in bpy.context.preferences.addons:
    sys.exit(1)
bpy.ops.wm.save_userpref()
"""


def extensions_dir(platform: str = sys.platform, environ: Mapping[str, str] = os.environ, home: Path | None = None) -> Path:
    """Blender's user_default extensions repository (honours BLENDER_USER_RESOURCES like Blender does)."""
    home = home or Path.home()
    if environ.get("BLENDER_USER_RESOURCES"):
        base = Path(environ["BLENDER_USER_RESOURCES"])
    elif platform == "darwin":
        base = home / "Library" / "Application Support" / "Blender" / VERSION
    elif platform == "win32":
        base = Path(environ["APPDATA"]) / "Blender Foundation" / "Blender" / VERSION
    else:
        base = Path(environ.get("XDG_CONFIG_HOME") or home / ".config") / "blender" / VERSION
    return base / "extensions" / "user_default"


def default_blender(platform: str = sys.platform) -> str:
    if platform == "darwin":
        return "/Applications/Blender.app/Contents/MacOS/Blender"
    if platform == "win32":
        return r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"
    return shutil.which("blender") or "/opt/blender/current/blender"


def app_python() -> str:
    """This environment's python; on Windows pythonw so no console window opens."""
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    return str(pythonw if pythonw.exists() else sys.executable)


def copy_addon(target_root: Path, port: int = PORT) -> Path:
    """Copy the add-on and write config.json. Re-installing keeps the token (a running app still uses it)."""
    target = target_root / SOURCE.name
    config_path = target / "config.json"
    token = json.loads(config_path.read_text(encoding="utf-8"))["token"] if config_path.exists() else secrets.token_hex(16)
    shutil.copytree(SOURCE, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "config.json"))
    config = {"port": port, "token": token, "cwd": str(ROOT),
              "command": [app_python(), "-m", "app", "--config", str(config_path)]}
    config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def enable(blender: str) -> None:
    subprocess.run([blender, "-b", "--python-exit-code", "1", "--python-expr", ENABLE], check=True,
                   stdout=subprocess.DEVNULL)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Blender 5.2에 도우미 애드온을 설치합니다.")
    parser.add_argument("--blender", default=default_blender(), help="Blender 실행 파일")
    args = parser.parse_args(argv)
    target = copy_addon(extensions_dir())
    print(f"애드온을 복사했어요: {target}")
    enable(args.blender)
    print("애드온을 켰어요. Blender를 (다시) 켜고 F10을 누르면 도우미 창이 떠요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
