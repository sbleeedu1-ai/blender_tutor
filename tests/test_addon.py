"""The add-on: its describe.py stays identical to the bench's, and (with Blender) it installs and builds the state."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.install import extensions_dir

ROOT = Path(__file__).resolve().parent.parent
BLENDER = os.environ.get("BLENDER", "/opt/blender/current/blender")
EXTRAS = {"language", "blender_version", "recent_ops", "file"}


def test_describe_copy_is_identical():
    bench = (ROOT / "bench" / "blender" / "describe.py").read_bytes()
    assert (ROOT / "addon" / "blender_tutor" / "describe.py").read_bytes() == bench, \
        "addon/blender_tutor/describe.py must be a copy of bench/blender/describe.py: cp bench/blender/describe.py addon/blender_tutor/"


def test_extensions_dir_per_platform(tmp_path):
    home = Path("/home/u")
    assert extensions_dir("linux", {}, home) == home / ".config/blender/5.2/extensions/user_default"
    assert extensions_dir("darwin", {}, home) == home / "Library/Application Support/Blender/5.2/extensions/user_default"
    assert extensions_dir("win32", {"APPDATA": "C:/AppData"}, home) == \
        Path("C:/AppData/Blender Foundation/Blender/5.2/extensions/user_default")
    assert extensions_dir("linux", {"BLENDER_USER_RESOURCES": str(tmp_path)}, home) == tmp_path / "extensions/user_default"


CHECK = """
import importlib, json, runpy, sys, bpy
mod = "bl_ext.user_default.blender_tutor"
assert mod in bpy.context.preferences.addons, "add-on not enabled after install"
addon = importlib.import_module(mod)
assert addon.op_name("OBJECT_OT_join") == "object.join"
state = addon.work_state(bpy.context)
bench = runpy.run_path(sys.argv[-2])["describe"]()
json.dump({"state": state, "bench": bench}, open(sys.argv[-1], "w"), default=str)
"""


@pytest.mark.blender
def test_install_enables_addon_and_builds_state(tmp_path):
    env = {**os.environ, "BLENDER_USER_RESOURCES": str(tmp_path / "blender")}
    subprocess.run([sys.executable, "-m", "app.install", "--blender", BLENDER], env=env, cwd=ROOT, check=True, timeout=300)
    config = json.loads((tmp_path / "blender/extensions/user_default/blender_tutor/config.json").read_text())
    assert config["port"] and len(config["token"]) == 32 and config["command"][1:3] == ["-m", "app"]

    out = tmp_path / "out.json"
    subprocess.run([BLENDER, "-b", "--python-exit-code", "1", "--python-expr", CHECK, "--",
                    str(ROOT / "bench/blender/describe.py"), str(out)], env=env, check=True, timeout=300,
                   stdout=subprocess.DEVNULL)
    got = json.loads(out.read_text())
    state, bench = got["state"], got["bench"]
    assert {k: v for k, v in state.items() if k not in EXTRAS} == bench
    assert state["language"] and state["blender_version"].startswith("5.2")
    assert isinstance(state["recent_ops"], list) and state["file"] == ""
    assert "Cube" in [o["name"] for o in state["objects"]]
