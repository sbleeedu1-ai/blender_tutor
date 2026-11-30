"""Start Blender in a virtual screen, play a job (scene + UI actions + checks) and read the result.

from bench.run import run_job
result = run_job({"scene": "...blend", "actions": [...], "checks": [...]}, out_dir)
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# More Blenders than this at once ran the cloud machine out of memory (11-26). A bigger machine sets BT_MAX_JOBS.
MAX_JOBS = int(os.environ.get("BT_MAX_JOBS") or 3)


def jobs(asked: int) -> int:
    """How many Blenders run at once: what -j asked for, never more than MAX_JOBS."""
    return max(1, min(asked, MAX_JOBS))
DRIVER = ROOT / "bench" / "blender" / "driver.py"
SCREEN = "1600x900x24"
_cache_lock = threading.Lock()


def blender_path() -> str:
    found = os.environ.get("BLENDER") or shutil.which("blender")
    if found:
        return found
    default = Path("/opt/blender/current/blender")
    if default.exists():
        return str(default)
    raise FileNotFoundError("Blender 5.2 not found: set BLENDER or run scripts/setup_cloud.sh")


def run_job(job: dict, out_dir: Path, timeout: float = 360) -> dict:
    """Run one job in a fresh Blender. Returns the driver's result plus `exit` and `log` (tail)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    job = {**job, "out": str(out_dir)}
    scene = job.get("scene")
    if scene and not Path(scene).exists():
        raise FileNotFoundError(scene)
    job_file = out_dir / "job.json"
    job_file.write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
    cmd = [blender_path(), "--factory-startup", "--enable-event-simulate"]
    if scene:
        # Copy the scene so a save inside the run never touches the source and relative paths keep working.
        work = Path(tempfile.mkdtemp(prefix="bench_"))
        local = work / Path(scene).name
        shutil.copy2(scene, local)
        cmd.append(str(local))
        for other in Path(scene).parent.iterdir():  # files the scene comes with (an FBX to import...)
            if other.is_file() and not other.suffix.startswith(".blend"):
                shutil.copy2(other, out_dir / other.name)
    cmd += ["--python", str(DRIVER), "--", str(job_file)]
    env = {**os.environ, "WAYLAND_DISPLAY": ""}
    full = ["xvfb-run", "-a", "-s", f"-screen 0 {SCREEN}"] + cmd
    log_file = out_dir / "blender.log"
    with open(log_file, "w", encoding="utf-8") as log_out:
        proc = subprocess.Popen(full, stdout=log_out, stderr=subprocess.STDOUT, env=env, start_new_session=True)
        reader = MenuReader(out_dir)
        deadline = time.time() + timeout
        try:
            while proc.poll() is None and time.time() < deadline:
                reader.answer_new()
                time.sleep(0.2)
        finally:  # a failed reading or the time limit must not leave Blender and Xvfb running
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
            reader.save()
        exit_code = proc.returncode if time.time() < deadline else "timeout"
    log = log_file.read_text(encoding="utf-8", errors="replace")
    result_file = out_dir / "result.json"
    if result_file.exists():
        result = json.loads(result_file.read_text(encoding="utf-8"))
    else:
        result = {"error": f"Blender ended without a result (exit {exit_code})", "checks": []}
    result["exit"] = exit_code
    if exit_code != 0 and not result.get("error"):
        result["error"] = f"Blender exit {exit_code}: {log[-300:]}"
    return result


class MenuReader:
    """While Blender runs, read each picture the driver leaves with a vision model and answer with its lines:
    menu-search results (menu_NN.png) and popup menus that do not search (popup_NN.png), each answered in
    <name>.json, so the driver can go to the right line or fail."""

    def __init__(self, out_dir: Path):
        self.out_dir = out_dir
        self.cache_file = ROOT / "runs" / "menu_read_cache.json"
        self.cache = json.loads(self.cache_file.read_text(encoding="utf-8")) if self.cache_file.exists() else {}
        self.client = None

    def answer_new(self):
        for png in sorted(self.out_dir.glob("*_[0-9][0-9].png")):
            kind = png.stem.split("_")[0]
            answer = png.with_suffix(".json")
            if kind not in READ_PROMPTS or answer.exists():
                continue
            raw = png.read_bytes()
            key = {"menu": "list:", "popup": "popup:"}[kind] + hashlib.sha1(raw).hexdigest()
            if key not in self.cache:
                if self.client is None:
                    from bench import budget
                    self.client = budget.client()
                self.cache[key] = read_menu_lines(self.client, base64.standard_b64encode(raw).decode(),
                                                  READ_PROMPTS[kind])
            part = answer.with_suffix(".part")  # the driver polls for the answer; never let it read half a file
            part.write_text(json.dumps(self.cache[key], ensure_ascii=False), encoding="utf-8")
            part.replace(answer)

    def save(self):
        if self.client is None:
            return
        self.cache_file.parent.mkdir(exist_ok=True)
        with _cache_lock:
            old = json.loads(self.cache_file.read_text(encoding="utf-8")) if self.cache_file.exists() else {}
            part = self.cache_file.with_suffix(f".{os.getpid()}.part")  # runs in other processes share it
            part.write_text(json.dumps({**old, **self.cache}, ensure_ascii=False), encoding="utf-8")
            part.replace(self.cache_file)


READ_PROMPTS = {
    "menu": "This is the top of Blender's menu search results (the first line is highlighted). "
            "Copy every result line from top to bottom exactly as shown, parts separated by ' > ', without the "
            "shortcut in parentheses and without icons. Reply with only a JSON array of strings; [] if there are "
            "no results.",
    "popup": "A Blender popup menu is open in this picture. Copy its rows that can be clicked, from top to bottom, "
             "exactly as shown, without the menu title, separator lines, shortcut text on the right or icons. "
             "Reply with only a JSON array of strings; [] if no popup menu is open.",
}


def read_menu_lines(client, data: str, prompt: str) -> list[str]:
    r = client.messages.create(
        model="claude-sonnet-5-5",
        max_tokens=600,
        thinking={"type": "between_tools"},
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": data}},
            {"type": "text", "text": prompt},
        ]}],
    )
    text = next((b.text for b in r.content if b.type == "text"), "[]")
    return json.loads(text[text.find("["): text.rfind("]") + 1] or "[]")


def passed(result: dict) -> bool:
    """A job passes when it ran without error, every step worked and every check holds."""
    if result.get("error"):
        return False
    if not all(s.get("ok") for s in result.get("setup_steps", []) + result.get("steps", [])):
        return False
    checks = result.get("checks", [])
    return bool(checks) and all(c["ok"] for c in checks)
