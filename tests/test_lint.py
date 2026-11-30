"""Lint runs with the tests, so a thread that only runs pytest before pushing sees what CI's `ruff check` sees.

Two PRs in a row went red in CI on ruff alone and needed a fix-up commit (#56 import order in a test, #59 import
order in a scene script): the threads ran the tests, not the linter (retros/2026-11-29.md). This adds no new rule;
it runs the same `ruff check .` that .github/workflows/ci.yml runs, one step earlier.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_ruff_check_passes():
    try:
        import ruff  # noqa: F401  (the dev group installs it; `uv run pytest` has it)
        cmd = [sys.executable, "-m", "ruff"]
    except ImportError:
        if not shutil.which("ruff"):
            pytest.skip("ruff is not installed here; CI runs it")
        cmd = ["ruff"]
    done = subprocess.run([*cmd, "check", "."], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, f"ruff check failed (fix with `uv run ruff check --fix .`):\n{done.stdout}{done.stderr}"
