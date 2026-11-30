"""Spot-check of our own grading by an outside AI (ChatGPT/Gemini app, pasted by the user): every offline grading
folder gets a paste-ready prompt with a mix of our verdicts, and a key file with what we decided.

    uv run python -m bench.spotcheck DIR [--n 10] [--seed 0]

Writes DIR/spotcheck_prompt.md (to attach), DIR/spotcheck_chat.txt (the one line to type with it) and DIR/spotcheck_key.json (our verdicts, not in the prompt).
Never for the check or sealed sets: their answers must not leave the bench (bench.evaluate skips them).
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from bench import strict

CHAT = "첨부 파일을 읽고 그 안의 지시대로 채점해 줘. 결과는 파일 끝의 표 형식으로만."  # the one line to type with the file
FORMAT = ("| 번호 | 판정(맞음/부분/틀림) | 이유(한 문장) |\n|---|---|---|\n| 1 | | |\n\n"
          "번호마다 한 줄. 표 밖에는 아무것도 쓰지 않는다.")


def make(folder: Path, n: int = 10, seed: int = 0) -> Path | None:
    graded = {}
    for out in sorted(folder.glob("*.strict.out.txt")):
        cid = out.name.split(".")[0]
        src = folder / f"{cid}.strict.in.md"
        if src.exists():
            graded[cid] = (strict.parse(out.read_text(encoding="utf-8"), require_claims=False).get("verdict"), src)
    if not graded:
        return None
    rng = random.Random(seed)
    by_verdict: dict[str, list[str]] = {}
    for cid, (v, _) in graded.items():
        by_verdict.setdefault(v, []).append(cid)
    picked: list[str] = []
    while len(picked) < min(n, len(graded)):  # round-robin over verdicts so passes and fails are both in
        for v in sorted(by_verdict):
            rest = [c for c in by_verdict[v] if c not in picked]
            if rest and len(picked) < n:
                picked.append(rng.choice(rest))
    rng.shuffle(picked)
    parts = ["# 채점 점검 요청\n\n아래는 Blender 5.2 초보자 도우미의 답 " + str(len(picked)) + "개다. 아래 채점 지시와 기준을 그대로 "
             "따라 하나씩 따로 채점해 달라. 다른 항목과 견주지 말 것.\n\n## 채점 지시와 기준\n\n" + strict.SYSTEM,
             "## 답할 꼴\n\n" + FORMAT]
    for i, cid in enumerate(picked, 1):
        parts.append(f"## {i}\n\n" + graded[cid][1].read_text(encoding="utf-8"))
    parts.append("## 다시: 답할 꼴\n\n위 " + str(len(picked)) + "개를 채점해 아래 표로만 답한다.\n\n" + FORMAT)
    prompt = folder / "spotcheck_prompt.md"
    prompt.write_text("\n\n".join(parts) + "\n", encoding="utf-8")
    (folder / "spotcheck_chat.txt").write_text(CHAT + "\n", encoding="utf-8")
    (folder / "spotcheck_key.json").write_text(json.dumps(
        [{"no": i, "id": cid, "ours": graded[cid][0]} for i, cid in enumerate(picked, 1)], ensure_ascii=False, indent=1),
        encoding="utf-8")
    return prompt


def agreement(folder: Path, pasted: str) -> dict:
    """Compare the pasted table with our verdicts: exact agreement and agreement on pass (맞음) vs not."""
    key = {k["no"]: k for k in json.loads((folder / "spotcheck_key.json").read_text(encoding="utf-8"))}
    theirs = {}
    for line in pasted.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and cells[0].isdigit() and cells[1] in ("맞음", "부분", "틀림"):
            theirs[int(cells[0])] = cells[1]
    rows = [(k["id"], k["ours"], theirs.get(no)) for no, k in sorted(key.items())]
    got = [r for r in rows if r[2]]
    return {"items": len(rows), "answered": len(got), "same": sum(a == b for _, a, b in got),
            "same_pass_or_not": sum((a == "맞음") == (b == "맞음") for _, a, b in got), "rows": rows}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--compare", help="file with the pasted reply table")
    a = ap.parse_args()
    if a.compare:
        print(json.dumps(agreement(Path(a.dir), Path(a.compare).read_text(encoding="utf-8")), ensure_ascii=False))
    else:
        print(make(Path(a.dir), a.n, a.seed))
