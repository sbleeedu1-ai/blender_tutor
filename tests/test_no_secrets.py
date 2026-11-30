"""No API key or .env file is ever committed: a pushed key cannot be taken back out of the history."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEY = re.compile(rb"sk-ant-[A-Za-z0-9_-]{20,}|sk-(?:proj-)?[A-Za-z0-9]{32,}|AIza[0-9A-Za-z_-]{35}|ghp_[A-Za-z0-9]{36}")


def tracked() -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


def test_pattern_finds_keys():
    assert KEY.search(b"x = 'sk-ant-" + b"a" * 40 + b"'") and KEY.search(b"AIza" + b"b" * 35)
    assert not KEY.search(b"BT_ANTHROPIC_API_KEY=... and sk-ant- alone")


def test_no_env_file_is_tracked():
    bad = [p for p in tracked() if Path(p).name == ".env" or Path(p).name.startswith(".env.")]
    assert not bad, f"committed env files: {bad}"


def test_no_key_in_tracked_files():
    bad = []
    for rel in tracked():
        p = ROOT / rel
        if p.is_file() and p.stat().st_size < 5_000_000 and KEY.search(p.read_bytes()):
            bad.append(rel)
    assert not bad, f"something shaped like an API key is committed in: {bad}. Remove it and rotate the key."
