"""The old project's strict rubric (bench/strict_rubric.md, set with the user 11-03..11-11), applied by an AI grader
to the answer text. It catches what replaying the answer cannot: wrong premises left standing, wrong explanations,
wrong alternatives, missing locations. Only "맞음" counts as passed. The grader does not know which product wrote
the answer and gets no corrections table (both products are graded under the same condition).
"""

from __future__ import annotations

import json
from pathlib import Path

from engine.answer import cost
from engine.state import state_text

MODEL = "claude-opus-5-5"  # the grader the 11-26 audit used, so numbers stay comparable
RUBRIC = (Path(__file__).resolve().parent / "strict_rubric.md").read_text(encoding="utf-8")
SYSTEM = ("너는 Blender 5.2 초보자 도우미의 답을 채점한다. 아래 채점 체크리스트(사용자가 정한 엄격 기준)를 그대로 "
          "적용한다. 애매하면 낮은 쪽을 적는다.\n4절의 청크 파일 검색·Blender 실행은 할 수 없으니 네 Blender 5.2 "
          "지식과 문항의 '핵심'으로 판단한다. 답을 쓴 제품이 무엇인지는 모른다.\n"
          "판정 전에 답이 사실로 말한 것(Blender 동작·화면 이름과 위치·설명서 내용·작업 상태)을 빠짐없이 하나씩 "
          "claims에 적고 참·거짓을 따진다. 거짓이 하나라도 있으면 3절 '사실과 다른 말'대로 판정한다.\n"
          'JSON만 답한다: {"claims":[{"claim":"답의 주장 한 가지","true":true,"how":"참·거짓 근거 한 구절"}],'
          '"verdict":"맞음|부분|틀림","why":"한국어 한 문장"}\n\n' + RUBRIC)


def request(case: dict, answer: str, state: dict | None) -> str:
    """The user message the grader gets (its system prompt is SYSTEM)."""
    core = "\n".join("- " + c for c in case.get("core") or case.get("must") or [])
    return (f"<question>\n{case['question']}\n</question>\n<핵심>\n{core}\n</핵심>\n<work_state>\n"
            f"{state_text(state) if state else '(없음)'}\n</work_state>\n<answer>\n{answer}\n</answer>")


def parse(text: str, require_claims: bool = True) -> dict:
    """The grader's JSON. It must list the answer's factual claims with true/false before its verdict
    (11-26: an outside check found our grader passing answers with false claims, so strict numbers ran high).
    A 맞음 with a false claim becomes 부분, not 틀림: the rubric never lets a false claim pass, but some false
    claims only cost one step (a wrong "not in the manual" aside, §3), and the grader that wrote 맞음 did not say which."""
    out = json.loads(text[text.find("{"): text.rfind("}") + 1])
    if not require_claims:
        return out
    claims = out.get("claims")
    if not isinstance(claims, list) or not claims or not all(isinstance(c, dict) and isinstance(c.get("true"), bool)
                                                              for c in claims):
        raise ValueError("strict grader reply has no non-empty claims list with true/false for each claim "
                         "(a reply from before 11-26's claims rule must be graded again)")
    if out.get("verdict") == "맞음" and any(not c["true"] for c in claims):
        out = {**out, "verdict": "부분", "adjusted": "false claim under 맞음"}
    return out


def grade(case: dict, answer: str, state: dict | None, client) -> dict:
    r = client.messages.create(model=MODEL, max_tokens=3000, output_config={"effort": "medium"},
                               system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
                               messages=[{"role": "user", "content": request(case, answer, state)}])
    out = parse(next((b.text for b in r.content if b.type == "text"), "{}"))
    out["dollars"] = cost(MODEL, r.usage)
    return out
