from bench import evaluate


def test_conflict_markers_stop_a_run(tmp_path):
    (tmp_path / "engine").mkdir()
    (tmp_path / "engine" / "a.py").write_text("x = 1\n<<<<<<< HEAD\ny = 2\n=======\ny = 3\n>>>>>>> main\n", encoding="utf-8")
    (tmp_path / "engine" / "ok.py").write_text("z = '<<<<<<<' in s\n", encoding="utf-8")
    assert evaluate.conflicted(tmp_path) == ["engine/a.py"]


def test_repo_has_no_conflict_markers():
    assert evaluate.conflicted() == []
