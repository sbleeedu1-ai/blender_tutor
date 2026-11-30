"""The guard files (daily cap, goal numbers, the "done" calculator, the watching tests, CI) change only with a
recorded reason: uv run python -m bench.freeze --guards "why". They are the user's rules made into code."""

from bench.freeze import GUARD_PATTERNS, ROOT, current, diff, recorded


def test_guards_match_their_freeze():
    changed = diff(recorded(guards=True)[1], current(guards=True))
    assert not changed, (
        f"guard files changed since the last guard freeze: {changed}. The daily cap and the goal numbers are the "
        "user's to set, and a guard is never loosened to get a change through. If the change is meant, run "
        'uv run python -m bench.freeze --guards "why" so the reason stays in bench/GUARDS.')


def test_every_guard_file_exists():
    missing = [p for p in GUARD_PATTERNS if not (ROOT / p).is_file()]
    assert not missing, f"guard files gone: {missing}"


def test_diff_names_every_changed_added_and_removed_file():
    """Both freeze tests stand on this function: if it said "nothing changed", they would pass whatever changed."""
    assert diff({"a": "1", "b": "2", "c": "3"}, {"a": "1", "b": "x", "d": "4"}) == ["b", "c", "d"]
    assert diff({"a": "1"}, {"a": "1"}) == []


def test_the_core_guards_cannot_be_dropped_from_the_list():
    core = {"bench/budget.py", "engine/spend.py", "goals.json", "scripts/goal_gap.py", "scripts/merge_pr.py",
            "bench/freeze.py", ".github/workflows/ci.yml", ".github/workflows/hold.yml", ".github/workflows/merge.yml",
            "tests/test_guards_frozen.py", "tests/test_bench_frozen.py", "tests/test_pr_split.py"}
    assert core <= set(GUARD_PATTERNS) and core <= current(guards=True).keys() <= set(GUARD_PATTERNS)
