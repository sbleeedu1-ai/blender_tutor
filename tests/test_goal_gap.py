"""scripts/goal_gap.py judges 'done' from ledger numbers, never from a missing or partial measurement."""

import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("goal_gap", ROOT / "scripts" / "goal_gap.py")
goal_gap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(goal_gap)

GOALS = {"goals": [{"id": "b", "what": "", "set": "check", "cases": 50, "metric": "solved", "target": 43},
                   {"id": "s", "what": "", "set": "check", "cases": 50, "metric": "strict", "target": 35}],
         "stale_hours": 24}
NOW = datetime(2026, 11, 27, tzinfo=timezone.utc)


def row(label, solved, strict, ts="2026-11-26T06:00:00+0000", offline="replay", set_="check", cases=50,
        proxy=False, frozen=True, dirty=False):
    return {"ts": ts, "label": label, "cases": cases, "solved": solved, "bench_frozen": frozen, "dirty": dirty,
            "strict": {"맞음": strict, "부분": 0, "틀림": 50 - strict},
            "args": {"set": set_, "offline": [offline, "x"], "proxy": proxy}}


def test_no_measurement_is_not_done():
    assert goal_gap.gaps(GOALS, [], NOW)["status"] == "WORK_REMAINS"


def test_below_target_names_biggest_gap_and_averages_runs_of_latest_label():
    rows = [row("old", 45, 40, ts="2026-11-25T00:00:00+0000"), row("it1", 17, 23), row("it1", 19, 20)]
    r = goal_gap.gaps(GOALS, rows, NOW)
    assert r["status"] == "WORK_REMAINS"
    assert r["biggest"]["id"] == "b" and r["biggest"]["current"] == 18


def test_dumps_other_sets_and_ungraded_strict_are_not_measurements():
    rows = [row("d", 50, 50, offline="dump"), row("dev", 54, 54, set_="dev", cases=54),
            row("ns", 44, 0) | {"strict": {"맞음": 0, "부분": 0, "틀림": 0}}]
    r = goal_gap.gaps(GOALS, rows, NOW)
    by = {g["id"]: g for g in r["goals"]}
    assert by["b"]["current"] == 44 and by["s"]["current"] is None and r["status"] == "WORK_REMAINS"


def test_all_met_only_when_every_goal_met():
    assert goal_gap.gaps(GOALS, [row("v", 44, 36)], NOW)["status"] == "ALL_MET"


def test_real_goals_file_reads_and_ledger_gives_a_status():
    goals = json.loads((ROOT / "goals.json").read_text(encoding="utf-8"))
    rows = goal_gap.load_rows(ROOT / "bench" / "ledger.jsonl")
    assert goal_gap.gaps(goals, rows, NOW)["status"] in {"WORK_REMAINS", "ALL_MET"}


def test_proxy_or_untrusted_runs_never_make_all_met():
    assert goal_gap.gaps(GOALS, [row("p", 50, 50, proxy=True)], NOW)["status"] == "WORK_REMAINS"
    assert goal_gap.gaps(GOALS, [row("u", 50, 50, dirty=True)], NOW)["status"] == "WORK_REMAINS"
    assert goal_gap.gaps(GOALS, [row("f", 50, 50, frozen=False)], NOW)["status"] == "WORK_REMAINS"


def test_latest_is_by_time_not_text_across_time_zones():
    rows = [row("kst", 44, 36, ts="2026-11-26T20:00:00+0900"), row("utc", 10, 10, ts="2026-11-26T12:00:00+0000")]
    assert goal_gap.gaps(GOALS, rows, NOW)["biggest"]["current"] == 10


def test_run_where_every_case_errored_is_not_a_measurement():
    rows = [row("ok", 17, 20, ts="2026-11-26T05:00:00+0000"),
            row("broken", 0, 0, ts="2026-11-26T06:00:00+0000") | {"errors": [f"C{i:02}" for i in range(1, 51)]}]
    r = goal_gap.gaps(GOALS, rows, NOW)
    assert {g["id"]: g for g in r["goals"]}["b"]["current"] == 17


def test_wish_goal_is_shown_but_never_decides_done():
    # 2026-11-28 user: first goal is the Blender count; the strict count is a wish
    goals = {"goals": [GOALS["goals"][0], GOALS["goals"][1] | {"wish": True}], "stale_hours": 24}
    r = goal_gap.gaps(goals, [row("v", 44, 10)], NOW)
    by = {g["id"]: g for g in r["goals"]}
    assert r["status"] == "ALL_MET" and by["s"]["current"] == 10 and not by["s"]["met"]
    assert "바람" in goal_gap.render(r)
    r = goal_gap.gaps(goals, [row("v", 10, 50)], NOW)
    assert r["status"] == "WORK_REMAINS" and r["biggest"]["id"] == "b"


def test_real_goals_first_goal_is_blender_and_strict_is_a_wish():
    goals = {g["id"]: g for g in json.loads((ROOT / "goals.json").read_text(encoding="utf-8"))["goals"]}
    assert not goals["check50_blender"].get("wish") and goals["check50_strict"].get("wish") is True


def test_replayed_answers_count_as_product_only_if_a_product_dump_wrote_them():
    # 11-28: n4_rb4 replayed a proxy dump's answers.jsonl and was read as a product measurement
    def given(label, folder):
        r = row(label, 45, 40, ts="2026-11-26T07:00:00+0000")
        r["args"]["answers"] = folder + "/answers.jsonl"
        return r
    proxy_dump = row("pd", 0, 0, offline="dump", proxy=True) | {"args": {"set": "check", "offline": ["dump", "/w/n4"], "proxy": True}}
    real_dump = row("rd", 0, 0, offline="dump") | {"args": {"set": "check", "offline": ["dump", "/w/p1"], "proxy": False}}
    assert goal_gap.gaps(GOALS, [proxy_dump, given("n4", "/w/n4")], NOW)["goals"][0]["current"] is None
    assert goal_gap.gaps(GOALS, [given("x", "/w/unknown")], NOW)["goals"][0]["current"] is None
    assert goal_gap.gaps(GOALS, [real_dump, given("p", "/w/p1")], NOW)["goals"][0]["current"] == 45


def test_answers_stitched_from_product_dumps_count_as_product(tmp_path):
    # 11-28: a real run split over two days was replayed from p12 = p1 + p2 answers
    for name, ids in (("p1", ["C01"]), ("p2", ["C02"]), ("px", ["C03"])):
        (tmp_path / name).mkdir()
        (tmp_path / name / "answers.jsonl").write_text(
            "".join(json.dumps({"id": i, "answer": f"답 {i}"}) + "\n" for i in ids), encoding="utf-8")
    (tmp_path / "p12").mkdir()
    (tmp_path / "p12" / "answers.jsonl").write_text(
        "".join(json.dumps({"id": i, "answer": f"답 {i}"}) + "\n" for i in ("C01", "C02")), encoding="utf-8")
    dumps = [row("d1", 0, 0, offline="dump") | {"args": {"set": "check", "offline": ["dump", str(tmp_path / "p1")]}},
             row("d2", 0, 0, offline="dump") | {"args": {"set": "check", "offline": ["dump", str(tmp_path / "p2")]}}]
    replay = row("p12", 23, 18) | {"args": {"set": "check", "offline": ["replay", "x"],
                                           "answers": str(tmp_path / "p12" / "answers.jsonl")}}
    assert not goal_gap._is_proxy(replay, dumps + [replay])
    mixed = replay | {"args": replay["args"] | {"answers": str(tmp_path / "px" / "answers.jsonl")}}
    assert goal_gap._is_proxy(mixed, dumps + [mixed])  # px was written by no product dump


def test_reached_but_untrusted_lower_is_better_is_not_the_biggest_gap():
    goals = {"goals": [{"id": "b", "what": "", "set": "check", "cases": 50, "metric": "solved", "target": 40},
                       {"id": "t", "what": "", "set": "check", "cases": 50, "metric": "first_text_median",
                        "target": 3.0, "lower_is_better": True}]}
    r = goal_gap.gaps(goals, [row("u", 23, 18, dirty=True) | {"first_text_median": 1.5}], NOW)
    assert r["biggest"]["id"] == "b"


def test_a_label_shared_with_an_untrusted_run_does_not_reach_the_goal():
    """11-28 outside review: under one label an uncommitted 10 and then a clean 4 averaged to 7 = ALL_MET at target 7,
    because only the latest run was asked whether it can be trusted."""
    goals = {"goals": [{"id": "b", "what": "", "set": "check", "cases": 10, "metric": "solved", "target": 7}]}
    clean = row("same", 4, 0, ts="2026-11-26T02:00:00+0000", cases=10)
    for bad in (row("same", 10, 0, ts="2026-11-26T01:00:00+0000", cases=10, dirty=True),
                row("same", 10, 0, ts="2026-11-26T01:00:00+0000", cases=10, frozen=False),
                row("same", 10, 0, ts="2026-11-26T01:00:00+0000", cases=10) | {"freeze": "an older freeze"}):
        r = goal_gap.gaps(goals, [bad, clean], NOW)
        assert r["status"] == "WORK_REMAINS" and r["goals"][0]["current"] == 4, bad
        assert "다른 판 1개는 뺌" in r["goals"][0]["note"]
    again = row("same", 6, 0, ts="2026-11-26T01:00:00+0000", cases=10)  # two clean runs are still averaged
    assert goal_gap.gaps(goals, [again, clean], NOW)["goals"][0]["current"] == 5


def test_a_run_of_another_size_is_not_this_goals_measurement():
    assert goal_gap.gaps(GOALS, [row("part", 44, 36, cases=49)], NOW)["goals"][0]["current"] is None


def test_shared_check_code_is_mains_and_never_an_older_one(tmp_path, monkeypatch):
    """Whichever branch measured last used to copy its own hourly_check.py to the shared folder."""
    said = {"log": "2026-11-28T08:00:00Z\n", "show": "# main's file\n", "rev-parse": "abc1234\n"}
    monkeypatch.setattr(goal_gap, "_git", lambda *a: said[a[0]])
    assert goal_gap.share_code(tmp_path) == "copied origin/main's files"
    assert (tmp_path / "hourly_check.py").read_text(encoding="utf-8") == "# main's file\n"
    said |= {"log": "2026-11-28T07:00:00Z\n", "show": "# an older main\n"}
    assert goal_gap.share_code(tmp_path) == "kept the newer copy"
    assert (tmp_path / "goal_gap.py").read_text(encoding="utf-8") == "# main's file\n"
    said["log"] = ""  # no origin/main at all: the files of this checkout, as before
    assert goal_gap.share_code(tmp_path).startswith("copied this checkout")
    assert "def gaps" in (tmp_path / "goal_gap.py").read_text(encoding="utf-8")
