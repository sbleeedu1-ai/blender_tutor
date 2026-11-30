import importlib.util
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("session_notes", ROOT / "scripts" / "session_notes.py")
notes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(notes)


def test_expired_rules_are_named_from_their_date_on():
    text = "## 발표까지만 (25) (만료 2026-12-03)\n- 규칙\n## 늘 (만료 2099-01-01)\n"
    assert notes.expired(text, date(2026, 12, 2)) == []
    assert notes.expired(text, date(2026, 12, 3)) == ["발표까지만 (25) (만료 2026-12-03)"]


def test_agents_md_end_dates_parse():
    notes.expired((ROOT / "AGENTS.md").read_text(encoding="utf-8"), date(2026, 11, 28))


def test_older_checkout_does_not_overwrite_a_newer_copy():
    head = "<!-- 자동 사본: 저장소 main abc1234 2026-11-28T06:00:00Z · 여기를 고치지 말고 … -->\n# x"
    assert notes.newer(head, "2026-11-28T05:00:00Z") and notes.newer(head, "2026-11-28T06:00:00Z")
    assert not notes.newer(head, "2026-11-28T07:00:00Z") and not notes.newer("# hand-written copy", "2026-11-28T07:00:00Z")


def test_share_writes_stamped_copies(tmp_path):
    written = notes.share(tmp_path)
    assert "AGENTS.md" in written and (tmp_path / "PLAN.md").read_text(encoding="utf-8").startswith("<!-- 자동 사본: 저장소 main ")
    assert notes.share(tmp_path) == []  # same commit: nothing to rewrite
