"""The bench (checks, scenes, driver, translator, graders) changes only through a new freeze with a reason."""

import subprocess

from bench import private
from bench.freeze import PRIVATE_KEY, ROOT, comparable, current, diff, recorded


def test_bench_matches_freeze():
    now = current()
    changed = diff(comparable(recorded()[1], now), now)
    assert not changed, (
        f"bench files changed since the last freeze: {changed}. If the change is meant, run "
        'uv run python -m bench.freeze "why" and re-measure every side you compare (old product too) '
        "before reporting numbers. Do not change a check because a run failed it.")


def test_everything_that_decides_a_score_is_in_the_freeze():
    files = current()
    assert {"bench/evaluate.py", "bench/cases.py", "bench/translate.py", "bench/strict.py", "bench/strict_rubric.md",
            "bench/blender/driver.py", "bench/private.py"} <= files.keys()
    for folder in ("dev", "dev2", "dev3", "scenes", "scene_scripts"):
        assert any(k.startswith(f"content/bench/{folder}/") for k in files), folder
    assert PRIVATE_KEY in recorded()[1], "the check set kept outside the repository must stay in the freeze"
    if private.folder():
        assert PRIVATE_KEY in files


def test_check_set_stays_out_of_the_public_repository():
    """2026-11-30: the repository is public. The 50 check cases, their scenes and scene scripts live only in the
    private folder (bench/private.py); a copy back into the repository would publish them."""
    out = subprocess.run(["git", "ls-files", "-z", "content/bench"], cwd=ROOT, capture_output=True, check=True)
    tracked = out.stdout.decode("utf-8").split("\0")
    leaked = [p for p in tracked if p.startswith(f"content/bench/{private.SET}/")
              or any(p.startswith(f"content/bench/{k}/{private.PREFIX}") for k in ("scenes", "scene_scripts"))]
    assert not leaked, f"check-set files are in the public repository: {len(leaked)} files. Remove them."
    assert private.KEY == PRIVATE_KEY


def test_frozen_lists_no_check_set_file():
    text = (ROOT / "bench" / "FROZEN").read_text(encoding="utf-8")
    assert f"content/bench/{private.SET}/" not in text and f"/{private.PREFIX}" not in text
