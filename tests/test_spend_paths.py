"""Every paid API call must go through engine/spend.py so the spend log and the daily cap see it."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_no_client_made_outside_spend():
    bad = []
    for p in list((ROOT / "engine").rglob("*.py")) + list((ROOT / "bench").rglob("*.py")) + list((ROOT / "addon").rglob("*.py")):
        text = p.read_text(encoding="utf-8")
        if p.name != "spend.py" and re.search(r"anthropic\.(Anthropic|AsyncAnthropic)\(", text):
            bad.append(p.name)
        if p.name != "search.py" and "embeddings.create" in text:
            bad.append(p.name)
    assert not bad, f"API client or call outside engine/spend.py / engine/search.py: {bad}"


def test_openai_and_google_are_used_for_embeddings_only():
    """2026-11-28 user: Google/OpenAI APIs are for the product's search embeddings, never for answers or grading."""
    chat = re.compile(r"chat\.completions|responses\.create|google\.generativeai|\bgenai\b|generativelanguage")
    bad = [p.relative_to(ROOT).as_posix() for d in ("engine", "bench", "addon", "app", "scripts")
           for p in (ROOT / d).rglob("*.py") if chat.search(p.read_text(encoding="utf-8"))]
    assert not bad, f"OpenAI/Google used for something other than embeddings: {bad}"
