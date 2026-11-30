"""Rules about how the bench is run that used to live only in documents (2026-11-28: rules into code)."""

from pathlib import Path

from bench import evaluate, run


def test_never_more_blenders_than_the_cap():
    assert run.jobs(8) == run.MAX_JOBS and run.jobs(2) == min(2, run.MAX_JOBS) and run.jobs(0) == 1


def test_check_set_prints_only_a_count():
    rec = {"id": "C07", "kind": "scene", "solved": False, "failed_checks": ["bevel width"], "strict": {"verdict": "틀림"}}
    line = evaluate.progress_line(rec, "check", 7, 50)
    assert line == "check 7/50" and "C07" not in line and "bevel" not in line
    assert evaluate.progress_line(rec | {"error": "Traceback ..."}, "check", 8, 50, errors=1) == "check 8/50 · broken 1"
    assert "C07" in evaluate.progress_line(rec, "dev3", 7, 28)  # development sets are for reading


def test_worker_folder_name_does_not_say_it_is_a_test():
    assert evaluate.telling(Path("/mnt/project-files/v2/w/k3x9")) == []
    assert evaluate.telling(Path("/mnt/project-files/v2/check50/run1")) == ["check"]
    assert set(evaluate.telling(Path("/tmp/Bench_Proxy"))) == {"bench", "proxy"}


def test_a_scoring_run_needs_a_written_expectation():
    from argparse import Namespace

    import pytest
    real = Namespace(offline=None, proxy=False)
    assert evaluate.needs_expect(real)
    assert evaluate.needs_expect(Namespace(offline=("replay", "x"), proxy=True))
    assert evaluate.needs_expect(Namespace(offline=("dump", "x"), proxy=False))  # a real dump spends money
    assert not evaluate.needs_expect(Namespace(offline=("dump", "x"), proxy=True))
    with pytest.raises(SystemExit):
        evaluate.main(["--offline", "replay", "/tmp/nowhere-k3x9", "--proxy"])


def test_a_real_dump_is_replayed_from_its_saved_answers(tmp_path):
    import pytest
    (tmp_path / "answers.jsonl").write_text("", encoding="utf-8")
    with pytest.raises(SystemExit):
        evaluate.main(["--offline", "replay", str(tmp_path), "--expect", "x"])


def test_a_known_cause_is_only_for_proxy_runs():
    import pytest
    with pytest.raises(SystemExit):
        evaluate.main(["--hint", "h.json", "--expect", "x"])


def test_the_answer_sees_the_add_on_state_and_the_translator_sees_the_screen():
    import re

    from bench.evaluate import PRODUCT_VERTS, SCREEN_VERTS, product_state
    src = (Path(__file__).resolve().parents[1] / "addon" / "blender_tutor" / "describe.py").read_text(encoding="utf-8")
    assert int(re.search(r"def describe\(max_verts=(\d+)\)", src).group(1)) == PRODUCT_VERTS
    small = {"name": "A", "verts": [[0, 0, 0]] * PRODUCT_VERTS}
    big = {"name": "B", "counts": {"verts": SCREEN_VERTS}, "verts": [[0, 0, 0]] * SCREEN_VERTS}
    out = product_state({"mode": "EDIT_MESH", "objects": [small, big]})
    assert out["objects"][0] == small and "verts" not in out["objects"][1] and out["mode"] == "EDIT_MESH"
