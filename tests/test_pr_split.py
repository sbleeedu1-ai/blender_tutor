"""A bench change (new freeze) and a product change never ride in the same PR.

Fixing the answers and the checks together can raise a score without the product getting better
(11-26 audit). bench/FROZEN changes only through `bench.freeze`; if the same diff also touches the
answer engine or the answer cards, this fails. Compares with the parent commit, which in CI is the
PR's base (checkout fetch-depth: 2), and includes uncommitted edits locally.

The same holds for the guards (bench/GUARDS: daily cap, goal numbers, the watching tests, CI): a change that
re-freezes a guard does not also change the product, so a guard is never loosened to let a product change in.
"""

import subprocess

from bench.freeze import GUARD_PATTERNS, ROOT

PRODUCT = ("engine/", "content/cards/")


def changed_since_parent() -> list[str]:
    parent = subprocess.run(["git", "rev-parse", "--verify", "-q", "HEAD^1"], cwd=ROOT, capture_output=True, text=True)
    if parent.returncode != 0 and is_root_commit():
        return []  # the public repository's first commit (2026-11-30) carries everything: nothing to split
    assert parent.returncode == 0, "no parent commit to compare with (CI needs checkout fetch-depth: 2)"
    out = subprocess.run(["git", "diff", "--name-only", "HEAD^1"], cwd=ROOT, capture_output=True, text=True, check=True)
    return out.stdout.split()


def is_root_commit() -> bool:
    """True only on a full clone whose HEAD has no parent, not on a shallow one that hides its parent."""
    shallow = subprocess.run(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT, capture_output=True, text=True)
    parents = subprocess.run(["git", "rev-list", "--parents", "-n", "1", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    return shallow.stdout.strip() == "false" and len(parents.stdout.split()) == 1


def mixed(paths: list[str]) -> list[str]:
    if "bench/FROZEN" not in paths and "bench/GUARDS" not in paths:
        return []
    return [p for p in paths if p.startswith(PRODUCT) and p not in GUARD_PATTERNS]  # engine/spend.py is a guard


def test_mixed_is_caught():
    assert mixed(["bench/FROZEN", "engine/answer.py", "CHANGELOG.md"]) == ["engine/answer.py"]
    assert mixed(["bench/FROZEN", "content/bench/dev3/E01.json"]) == []
    assert mixed(["engine/answer.py", "content/cards/a.yaml"]) == []
    assert mixed(["bench/GUARDS", "goals.json", "engine/answer.py"]) == ["engine/answer.py"]
    assert mixed(["bench/GUARDS", "engine/spend.py", "bench/budget.py"]) == []


def test_bench_and_product_not_in_one_change():
    product = mixed(changed_since_parent())
    assert not product, (
        f"bench/FROZEN or bench/GUARDS changed together with product files {product}. Put the bench or guard "
        "change in its own PR (re-freeze there; re-measure after a bench change), then the product change in another.")
