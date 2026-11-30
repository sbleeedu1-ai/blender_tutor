"""강사용 반 진도 표: 학생들이 보낸 진도 파일(curriculum.py [진도 파일 저장]) 묶음을 HTML 한 장으로.

    python3 scripts/class_report.py 진도폴더/ -o 반진도.html
    python3 scripts/class_report.py --demo -o 반진도_예시.html     # 예시 학생 6명(지어낸 데이터, 화면 맨 위에 표시)

서버도 계정도 없는 최소 형태다. 학생이 파일을 메신저·과제함으로 내면 강사가 폴더에 모아 돌린다(초안: PLAN 2단계의
서버·계정이 생기면 이 표를 그쪽으로 옮긴다). API를 부르지 않는다.
"""

from __future__ import annotations

import argparse
import html
import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "addon" / "blender_tutor"))
import curriculum_map as cm  # noqa: E402

# docs/design_system.md와 같은 색: 주황은 '지금'에만, 초록은 완료 ✓에만
BRAND, DONE, DIM, BG, CARD, EDGE, TEXT = "#FFA63D", "#4CC38A", "#8F8F8F", "#141414", "#1D1D1D", "#404040", "#F0F0F0"


def load_records(folder: Path) -> list[dict]:
    """폴더 안 진도 파일. 같은 학생(같은 id, 없으면 같은 이름) 파일이 여럿이면 가장 늦게 저장한 것.
    이름을 안 적은 학생이 여럿이어도 id가 달라 서로 덮지 않는다."""
    latest: dict[str, dict] = {}
    for path in sorted(folder.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if data.get("kind") != "blender_tutor_progress":
            continue
        key = data.get("id") or data["learner"]
        old = latest.get(key)
        if old is None or (data.get("saved_at") or "") > (old.get("saved_at") or ""):
            latest[key] = data
    return sorted(latest.values(), key=lambda r: r["learner"])


def demo_records(now: datetime) -> list[dict]:
    """발표·시험용 예시 반. 사람 이름이 아닌 '학생 A' 꼴로만 쓴다."""
    cur = cm.load()
    base = [u["id"] for u in cur["units"] if u["track"] == "F"]
    plans = [  # (이름, 갈래, 끝낸 기초 수, 과정, 지금 단계 이름, 그 단계에 머문 분, 마지막 활동 며칠 전)
        ("학생 A", "D2", 12, None, None, 0, 0), ("학생 B", "basic", 6, "shield", "테두리 안쪽 면 만들기", 35, 0),
        ("학생 C", "D6", 9, "shield", "가운데 장식 붙이기", 5, 1), ("학생 D", "D4", 5, "sword", "칼끝 뾰족하게 다듬기", 48, 0),
        ("학생 E", "basic", 6, "shield", "테두리 안쪽 면 만들기", 26, 2), ("학생 F", "D8", 1, "sword", "칼날 늘리기", 3, 9),
    ]
    out = []
    for name, goal, n_done, course_id, step, stay, away in plans:
        t = now - timedelta(days=away)
        prog = cm.new_progress() | {"learner": name, "goal": goal}
        for uid in base[:n_done]:
            cm.mark_self(prog, uid, t.isoformat(timespec="seconds"))
        if name == "학생 E":  # 배율 굳히기를 도우미가 대신 해 줌: F07은 따라 하기로 끝난 것으로 치지 않는다
            prog["courses"] = {"sword": {"finished": ["join-parts", "apply-scale", "bevel-edges"], "complete": False,
                                         "helped": ["apply-scale"]}}
        if step:
            prog["current"] = {"course": course_id, "step_name": step, "complete": False,
                               "since": (t - timedelta(minutes=stay)).isoformat(timespec="seconds")}
        prog["last_active"] = t.isoformat(timespec="seconds")
        rec = cm.summary(cur, prog)
        rec["saved_at"] = t.isoformat(timespec="seconds")
        out.append(rec)
    return out


def _cell(uid: str, rec: dict) -> str:
    helped = uid in rec.get("helped", [])
    if uid in rec["done"]:
        how = {"auto": "따라 하기로 확인", "review": "작품 검사 통과"}.get(rec["done"][uid], "스스로 표시")
        how += " · 도우미 도움 받음" if helped else ""
        return f'<td class="c done" title="{how}">✓</td>'
    if helped:
        return '<td class="c help" title="도우미가 대신 해 준 단계가 있어요">△</td>'
    if rec.get("next") == uid:
        return '<td class="c now" title="지금 할 단원">▶</td>'
    return '<td class="c">·</td>'


def render(records: list[dict], now: datetime, demo: bool = False) -> str:
    cur = cm.load()
    units = cm.units_by_id(cur)
    base = [u["id"] for u in cur["units"] if u["track"] == "F"]
    stamp = now.isoformat(timespec="seconds")
    helps = [(r, cm.needs_help(r, stamp)) for r in records]
    helps = [(r, why) for r, why in helps if why]
    week = sum(1 for r in records if (m := cm.minutes_between(r.get("last_active"), stamp)) is not None and m <= 7 * 24 * 60)
    avg = sum(r["base_done"] for r in records) / len(records) if records else 0
    stuck = Counter(r["next"] for r in records if r.get("next")).most_common(3)

    e = html.escape
    rows = []
    for r in records:
        why = cm.needs_help(r, stamp)
        flag = f'<span class="flag">{e(why)}</span>' if why else ""
        rows.append(f'<tr class="s"><th>{e(r["learner"])}{flag}</th><td class="goal">{e(r["goal_name"])}</td>'
                    + "".join(_cell(uid, r) for uid in base)
                    + f'<td class="num">{r["path_done"]}/{r["path_total"]}</td></tr>')
    head = "".join(f'<th class="c" title="{e(units[uid]["name"])}">{uid[1:]}</th>' for uid in base)
    help_list = "".join(f"<li><b>{e(r['learner'])}</b> · {e(why)}</li>" for r, why in helps) or "<li>지금은 없어요.</li>"
    stuck_list = "".join(f"<li><b>{e(uid)} {e(units[uid]['name'])}</b> · {n}명이 지금 여기</li>" for uid, n in stuck) or "<li>—</li>"
    legend = " · ".join(f"{uid[1:]} {e(units[uid]['name'])}" for uid in base)
    banner = '<p class="demo">예시 데이터예요. 실제 학생이 아니라 화면을 보여 주려고 지어낸 반이에요.</p>' if demo else ""
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>반 진도</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.min.css">
<style>
:root {{ --brand:{BRAND}; --done:{DONE}; --dim:{DIM}; --bg:{BG}; --card:{CARD}; --edge:{EDGE}; --text:{TEXT}; }}
body {{ margin:0; background:var(--bg); color:var(--text); font-family:Pretendard, system-ui, sans-serif; }}
main {{ max-width:1100px; margin:0 auto; padding:24px 16px 48px; }}
h1 {{ font-size:22px; margin:0 0 4px; }} h2 {{ font-size:15px; margin:0 0 8px; color:var(--dim); font-weight:600; }}
.sub {{ color:var(--dim); margin:0 0 20px; font-size:13px; }}
.demo {{ border-left:3px solid var(--brand); background:var(--card); padding:8px 12px; font-size:13px; }}
.tiles {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:12px; margin-bottom:16px; }}
.tile, .box {{ background:var(--card); border:1px solid var(--edge); border-radius:4px; padding:14px 16px; }}
.tile b {{ display:block; font-size:26px; margin-top:4px; }}
.two {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(300px,1fr)); gap:12px; margin-bottom:16px; }}
ul {{ margin:0; padding-left:18px; line-height:1.8; font-size:14px; }}
.scroll {{ overflow-x:auto; }}
table {{ border-collapse:collapse; width:100%; font-size:14px; }}
th, td {{ padding:8px 6px; border-bottom:1px solid var(--edge); text-align:left; white-space:nowrap; }}
thead th {{ color:var(--dim); font-weight:600; font-size:12px; }}
.c {{ text-align:center; width:28px; color:var(--dim); }} .done {{ color:var(--done); }} .now {{ color:var(--brand); }} .help {{ color:var(--brand); }}
.goal, .num {{ color:var(--dim); font-size:13px; }}
.flag {{ display:block; color:var(--brand); font-size:12px; font-weight:400; }}
.legend {{ color:var(--dim); font-size:12px; line-height:1.7; margin-top:10px; white-space:normal; }}
</style></head><body><main>
{banner}
<h1>반 진도</h1>
<p class="sub">학생 {len(records)}명 · {now.astimezone().strftime('%Y-%m-%d %H:%M')} 기준 · ✓ 끝낸 단원, ▶ 지금 할 단원, △ 도우미가 대신 해 준 단계가 있는 단원</p>
<div class="tiles">
<div class="tile">기초 평균<b>{avg:.1f} / {len(base)}</b></div>
<div class="tile">먼저 볼 학생<b>{len(helps)}명</b></div>
<div class="tile">지난 7일 들어온 학생<b>{week}명</b></div>
</div>
<div class="two">
<div class="box"><h2>먼저 볼 학생 (한 단계 {cm.STUCK_MINUTES}분 넘게, 또는 {cm.AWAY_DAYS}일 넘게 쉼)</h2><ul>{help_list}</ul></div>
<div class="box"><h2>수업에서 다시 다룰 단원</h2><ul>{stuck_list}</ul></div>
</div>
<div class="box scroll"><h2>기초 12단원</h2>
<table><thead><tr><th>학생</th><th>갈래</th>{head}<th>내 길</th></tr></thead><tbody>
{''.join(rows)}
</tbody></table>
<p class="legend">{legend}</p></div>
</main></body></html>
"""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folder", nargs="?", type=Path, help="학생 진도 파일(.json)을 모아 둔 폴더")
    ap.add_argument("-o", "--out", type=Path, default=Path("반진도.html"))
    ap.add_argument("--demo", action="store_true", help="예시 학생 6명으로 만들기")
    args = ap.parse_args(argv)
    now = datetime.now(timezone.utc)
    if args.demo:
        records = demo_records(now)
    elif args.folder:
        records = load_records(args.folder)
    else:
        ap.error("폴더를 주거나 --demo를 쓰세요")
    args.out.write_text(render(records, now, demo=args.demo), encoding="utf-8")
    print(f"{args.out} ({len(records)}명)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
