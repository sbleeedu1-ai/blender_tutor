#!/usr/bin/env python3
"""The packet a separate reviewer reads before a PR merges (AGENTS.md '따로 리뷰', 11-30 user).

    python3 scripts/review_packet.py               # this branch against origin/main, printed
    python3 scripts/review_packet.py --base main   # against another base

The thread that made the PR gives this text, and nothing else, to a reviewer with no earlier context: a new
subagent (subscription, no API money), effort medium. The reviewer may read the repository to compare, never the
thread. Its last line is the verdict, posted as a PR comment; scripts/merge_pr.py merges only a head it approved
and stops the PR after 3 failed tries. Rework fixes only what the review named.

Question sets and the measurement record are left out of the diff (AGENTS.md 측정: they never leave the repo).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WITHHELD = ("content/bench/", "bench/ledger.jsonl")  # names shown, contents never put in the packet
UI = ("app/", "addon/", "docs/design_system.md")  # a diff here is also read against the design guide

ASK = """너는 이 저장소의 PR을 처음 보는 검토자다. 아래 diff와 사용자가 정한 것 목록만 받았다.
만든 사람의 설명이나 대화는 일부러 주지 않았다. 저장소 파일은 비교하려고 얼마든지 읽어도 된다({root}).

찾을 것(증거가 있는 것만, 파일:줄과 함께):
1. 정했는데 안 만든 것: 이 diff가 목록의 항목을 done으로 바꿨거나 만들었다고 하는데 코드에 실제로 없거나 반쪽인 것.
2. 정한 것과 어긋나는 것: 목록에서 dropped가 아닌 항목과 반대로 가는 변경(예: 애드온이 Blender 안에 다시 그림).
3. 겹치는 것: 저장소에 이미 있는 화면·함수·스크립트와 같은 일을 하는 것을 또 만든 것(먼저 grep으로 찾아본다).
4. 디자인 기준에서 벗어난 것: UI 파일이 바뀌었으면 docs/design_system.md와 addon/blender_tutor/hud_style.py의 값(색·글꼴·버튼 이름)과 다른 것.
5. 틀린 코드: 돌리면 틀리거나 깨지는 것, 시험이 실제로는 아무것도 지키지 않는 것.
6. 증거 없는 성공 주장: CHANGELOG·문서·decisions.json에 "됐다·통과·done"이나 숫자를 적었는데 돌린 명령, 저장된 파일, 측정 기록 줄 같은 확인할 곳이 없는 것("빌드 통과"만으로는 증거가 아니다).
취향, 이름 짓기, 더 낫게 할 수 있는 것은 적지 않는다. 확신이 없는 것은 "확인 필요"로 따로 적고 판정에 넣지 않는다.

보고 꼴:
- 첫 줄: 읽은 범위(diff 파일 수와 마지막 파일 이름).
- 찾은 것마다 한 줄: [번호 1-6] 파일:줄 - 무엇이 왜 문제인지.
- 마지막 줄은 아래 둘 중 하나를 앞 칸을 비우지 않고 그대로 쓴다(여기 예시는 앞에 칸을 둬서 판정으로 읽히지 않는다):
    independent-review: approve {sha}
    independent-review: changes {sha}
찾은 것이 하나라도 있으면 changes다."""


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True).stdout


def packet(base: str) -> str:
    sha = git("rev-parse", "HEAD").strip()
    files = [f for f in git("diff", "--name-only", f"{base}...HEAD").splitlines() if f]
    shown = [f for f in files if not f.startswith(WITHHELD)]
    held = [f for f in files if f not in shown]
    diff = git("diff", f"{base}...HEAD", "--", *shown) if shown else "(no file to show)"
    decisions = json.loads((ROOT / "decisions.json").read_text(encoding="utf-8"))["items"]
    lines = [ASK.format(root=ROOT, sha=sha), "", f"## 사용자가 정한 것 (decisions.json, {len(decisions)}개)"]
    lines += [f"- {d['id']} [{d['status']}] {d['what']}" + (f" (어디: {d['where']})" if d["where"] else "")
              for d in decisions]
    if any(f.startswith(UI) for f in files):
        lines += ["", "## UI 파일이 바뀜: docs/design_system.md, addon/blender_tutor/hud_style.py와 견줄 것"]
    if held:
        lines += ["", "## 내용을 빼고 이름만 보이는 파일", *[f"- {f}" for f in held]]
    lines += ["", f"## diff ({base}...{sha[:7]}, 파일 {len(files)}개: {', '.join(files)})", diff]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--base", default="origin/main")
    print(packet(ap.parse_args().base))
    return 0


if __name__ == "__main__":
    sys.exit(main())
