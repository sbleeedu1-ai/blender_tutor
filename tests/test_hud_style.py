"""따라 하기 화면 규격이 한곳(addon/blender_tutor/hud_style.py)에만 있는지. 기준 문서는 design_system.md.

11-26 사용자: 자세히 카드·사이드바만 다른 모양이 되어 "디자인 통일성은 갖춰야지". 면마다 색·말을 따로 쓰면 다시 어긋나니 막는다.
"""

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "addon" / "blender_tutor"))
import hud_style  # noqa: E402

PRACTICE = ROOT / "addon" / "blender_tutor" / "practice.py"
LABELS = ("BACK", "NEXT", "DETAIL", "DETAIL_CLOSE", "CLOSE", "YES", "YES_LAST", "STAY", "FOLD_TIP", "CARD_TITLE", "FOLDED", "TAB")


def _tree():
    return ast.parse(PRACTICE.read_text(encoding="utf-8"))


def test_no_raw_colors_in_practice():
    """색(0~1 숫자 3·4개 묶음)은 hud_style에서만 정한다."""
    found = []
    for node in ast.walk(_tree()):
        if isinstance(node, ast.Tuple) and len(node.elts) in (3, 4):
            vals = [e.value for e in node.elts if isinstance(e, ast.Constant) and type(e.value) in (int, float)]
            if len(vals) == len(node.elts) and all(0 <= v <= 1 for v in vals):
                found.append(f"{node.lineno}: {tuple(vals)}")
    assert not found, "practice.py에 직접 쓴 색(hud_style.py로 옮길 것): " + ", ".join(found)


def test_no_raw_labels_in_practice():
    """버튼·이름표 글자는 hud_style의 말을 쓴다(같은 단추가 면마다 다른 이름이 되지 않게)."""
    labels = {getattr(hud_style, name) for name in LABELS}
    found = [f"{n.lineno}: {n.value!r}" for n in ast.walk(_tree())
             if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value in labels]
    assert not found, "practice.py에 직접 쓴 단추·이름표 글자: " + ", ".join(found)


def test_course_text_uses_unified_terms():
    """과정 글(안내·지시·힌트 등)에는 정한 말만: 단추→버튼, 클릭→누르기, 글자판→키보드. 줄 머리 # 주석은 뺀다."""
    found = []
    for path in sorted((ROOT / "content" / "courses").glob("*.yaml")):
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            for bad, good in hud_style.TERMS.items():
                if re.search(bad, line):
                    found.append(f"{path.name}:{i} '{bad}' → '{good}'")
    assert not found, "\n".join(found)


def test_no_raw_colors_in_app():
    """바깥 도우미 앱(app/)도 같은 색만 쓴다: 글 속 #rrggbb와 QColor(...)를 막는다(색은 app/hud.py가 hud_style에서 만든다).
    설명 글(docstring)은 뺀다. 11-30 사용자: 파란 ? 동그라미와 회색 창이 "우리 정한 디자인 가이드 어딨냐고"."""
    found = []
    for path in sorted((ROOT / "app").glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docs = {id(n.body[0].value) for n in ast.walk(tree)
                if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and n.body
                and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
                if re.search(r"#[0-9a-fA-F]{6}\b", node.value):
                    found.append(f"{path.name}:{node.lineno}")
            if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) == "QColor":
                found.append(f"{path.name}:{node.lineno} QColor(...)")
    assert not found, "app/에 직접 쓴 색(hud_style.py 값을 app/hud.py로 쓸 것): " + ", ".join(found)
