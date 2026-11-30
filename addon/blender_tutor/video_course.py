"""YouTube 영상 → 따라 하기 연습 과정(반자동, 돈 0원). Blender 없이 돈다(bpy를 쓰지 않음).

사용자가 영상의 '스크립트 표시' 글을 복사해 오면, 정해진 규칙표(RULES)로 자막에서 조작을 찾아 course.py가 읽는
과정(JSON과 같은 꼴)을 만든다. LLM·API를 부르지 않는다. 기준 설계: /mnt/project-files/v2/youtube_to_course.md.

- 감지는 course.CONDITIONS 안에서만 고른다. 고를 수 없는 조작은 감지 없이 둔다 → 사용자가 [다음]을 눌러 넘긴다("했나요?").
- 모든 조작·단계에 영상 시각 링크를 단다. 값·대상이 화면에만 있는 조작은 "영상 m:ss를 보세요"로 안내한다.
- 안내 글은 규칙표의 우리 말 글이다. 자막 문장은 옮기지 않는다(저작권, youtube_to_course.md '위험').
- 영상 버전이 5.2보다 옛것이면 자막에 나온 옛 기능에 차이 카드(VERSION_DIFFS)를 단계의 '자주 막히는 곳'에 붙인다.
- 만든 과정은 그 사용자 컴퓨터에만 둔다(저장소·서버에 쌓지 않음).
"""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

try:
    from .course import condition_problem
except ImportError:  # 시험·scripts에서는 이 폴더를 sys.path에 넣고 바로 읽는다
    from course import condition_problem

TARGET = (5, 2)
SHORT_MAX = 74  # scripts/build_courses.py SHORT_MAX와 같은 한도(대화창 두 줄)
MERGE_SECONDS = 25  # 같은 조작을 이 안에 또 말하면 한 번으로 친다
STEP_MAX_OPS = 5
STEP_GAP = 75  # 조작 사이가 이보다 벌어지면 단계를 나눈다
SPARSE_PER_MINUTE = 1.0  # 영상 1분에 뽑은 조작이 이보다 적으면 "자막만으로는 거의 못 뽑음"을 알린다(노드·설정값 영상)
AXIS_REACH = 45  # 조작 말 뒤 이 글자 수 안에 나온 축만 그 조작의 축으로 친다

# --- 자막 읽기 -------------------------------------------------------------------------------

_STAMP = re.compile(r"^\s*((?:\d{1,2}:)?\d{1,2}:\d{2})\b\s*(.*)$")
# 화면 읽기용 시각 글(한국어 화면 "1분 5초", 영어 화면 "1 minute, 5 seconds")은 버린다
_SPOKEN = re.compile(r"^(?:\d+\s*시간\s*)?(?:\d+\s*분\s*)?(?:\d+\s*초)?\s*|^(?:\d+\s+hours?,?\s*)?(?:\d+\s+minutes?,?\s*)?(?:\d+\s+seconds?)?\s*")
_NOISE = re.compile(r"\[(?:음악|박수|웃음|Music|Applause|Laughter)\]", re.I)


def seconds(stamp: str) -> int:
    total = 0
    for part in stamp.split(":"):
        total = total * 60 + int(part)
    return total


def clock(sec: int) -> str:
    h, rest = divmod(int(sec), 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def parse_transcript(text: str) -> list[tuple[int, str]]:
    """'스크립트 표시' 패널에서 복사한 글 → [(초, 말)]. 시각이 줄 앞에 있거나 따로 한 줄인 꼴을 모두 받는다."""
    segments: list[list] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _STAMP.match(line)
        if m:
            rest = _SPOKEN.sub("", m.group(2), count=1).strip()
            segments.append([seconds(m.group(1)), rest])
        elif segments:
            if not segments[-1][1] and _SPOKEN.fullmatch(line):
                continue  # 시각 다음 줄의 "2초"
            segments[-1][1] = (segments[-1][1] + " " + line).strip()
    return [(t, _NOISE.sub("", s).strip()) for t, s in segments if _NOISE.sub("", s).strip()]


def video_id(url: str) -> str | None:
    u = urlparse(url.strip())
    if u.hostname and u.hostname.endswith("youtu.be"):
        return u.path.strip("/").split("/")[0] or None
    if u.hostname and "youtube" in u.hostname:
        if u.path.startswith(("/shorts/", "/embed/", "/live/")):
            return u.path.split("/")[2] or None
        return (parse_qs(u.query).get("v") or [None])[0]
    return None


def at_url(vid: str, sec: int) -> str:
    return f"https://www.youtube.com/watch?v={vid}&t={int(sec)}s"


# --- 버전 -----------------------------------------------------------------------------------

_VERSION = re.compile(r"(?:blender|블렌더)\s*v?(\d)(?:\.(\d{1,2}))?(?!\d|\.\d)", re.I)


def detect_version(*texts: str) -> tuple[int, int | None] | None:
    """제목·설명·자막에 적힌 Blender 버전(앞 글을 먼저 본다). 업로드 날짜로 짐작하지 않는다(06_feature_version_cards.md)."""
    for text in texts:
        for m in _VERSION.finditer(text or ""):
            major = int(m.group(1))
            if 2 <= major <= 9:
                return major, (int(m.group(2)) if m.group(2) else None)
    return None


def version_text(v: tuple[int, int | None] | None) -> str:
    if v is None:
        return "버전 모름"
    return f"Blender {v[0]}.{v[1]}" if v[1] is not None else f"Blender {v[0]}.x"


def older_than(v: tuple[int, int | None] | None, changed: tuple[int, int]) -> bool | None:
    """영상이 그 변경 전 버전인가. 모르면 None."""
    if v is None:
        return None
    if v[1] is None:  # "Blender 5"처럼 큰 번호만: 5.0 이상인 것만 안다
        if v[0] < changed[0]:
            return True
        return False if (v[0], 0) >= changed else None
    return v < changed


# 옛 화면 → 5.2. 근거는 /mnt/project-files/curriculum/06_feature_version_cards.md(첫 10줄)와 공식 릴리스 노트.
NOTES = "https://developer.blender.org/docs/release_notes/"
VERSION_DIFFS = [
    {"id": "collection-number-keys", "since": (5, 0), "pat": r"(?:number|숫자)\s*keys?.{0,40}collection|collection.{0,40}(?:number|숫자)\s*keys?",
     "card": "숫자키로 컬렉션을 숨기는 것은 5.0부터 아웃라이너 위에 마우스를 둘 때만 돼요.", "src": NOTES + "5.0/"},
    {"id": "face-orientation-blue", "since": (4, 4), "pat": r"face orientation|면\s*방향",
     "card": "면 방향 표시에서 앞면은 4.4부터 파랑이 아니라 투명해요. 빨간 면만 뒤집힌 면이에요.", "src": NOTES + "4.4/"},
    {"id": "sculpt-brush-shelf", "since": (4, 3), "pat": r"sculpt\w*.{0,60}brush|brush.{0,60}sculpt|스컬\w*.{0,30}브러시",
     "card": "스컬프팅 브러시는 4.3부터 왼쪽 도구 막대가 아니라 아래 [[Asset Shelf]]에서 골라요.", "src": NOTES + "4.3/"},
    {"id": "bone-layers", "since": (4, 0), "pat": r"bone\s*layers?|본\s*레이어|뼈대\s*레이어",
     "card": "Bone Layers는 4.0부터 [[Bone Collections]] 목록으로 바뀌었어요.", "src": NOTES + "4.0/"},
    {"id": "action-slots", "since": (4, 4), "pat": r"action\s*editor|액션\s*에디터",
     "card": "액션은 4.4부터 [[Action Slots]]로 여러 물체가 나눠 써요. 영상과 칸 모양이 달라요.", "src": NOTES + "4.4/"},
    {"id": "addons-to-extensions", "since": (4, 2), "pat": r"3d\s*print\s*toolbox|add-?ons?\W{0,3}(?:tab|panel|enable|tick)|애드온.{0,20}(?:켜|체크)",
     "card": "기본 애드온 일부는 4.2부터 [[Get Extensions]]에서 설치해요(예: 3D Print Toolbox).", "src": NOTES + "4.2/"},
    {"id": "boolean-fast", "since": (5, 0), "pat": r"boolean.{0,80}\bfast\b|불리언.{0,40}(?:fast|패스트)",
     "card": "Boolean의 해법 'Fast'는 5.0부터 'Float'라는 이름이에요('Manifold'도 생겼어요).", "src": NOTES + "5.0/"},
    {"id": "array-node", "since": (5, 0), "pat": r"array\s*modifier|어레이|배열\s*모디파이어",
     "card": "5.0부터 [[Add Modifier]] > [[Generate]] 맨 위 'Array'는 노드 기반 새 것이고, 영상의 것은 'Array (Legacy)'예요.", "src": NOTES + "5.0/"},
    {"id": "use-nodes", "since": (5, 0), "pat": r"use\s*nodes|유즈\s*노드",
     "card": "'Use Nodes' 버튼은 없어졌어요. 재질은 5.0부터, 빛은 5.1부터 늘 노드를 써요.", "src": NOTES + "5.0/"},
    {"id": "focus-mode", "since": (5, 0), "pat": r"full\s*screen\s*area|전체\s*화면\s*영역",
     "card": "'Full Screen Area'는 5.0부터 'Focus Mode'라는 이름이에요.", "src": NOTES + "5.0/"},
    {"id": "auto-smooth", "since": (4, 1), "pat": r"auto\s*smooth|오토\s*스무스|자동\s*스무스",
     "card": "Auto Smooth 칸은 4.1부터 없어요. [[Shade Auto Smooth]](모디파이어로 붙음)를 써요.", "src": NOTES + "4.1/"},
    {"id": "eevee-bloom", "since": (4, 2), "pat": r"\bbloom\b|블룸",
     "card": "EEVEE의 Bloom 칸은 4.2부터 없어요. 빛 번짐은 컴포지터의 [[Glare]] 노드로 해요.", "src": NOTES + "4.2/"},
    {"id": "blend-mode", "since": (4, 2), "pat": r"blend\s*mode|alpha\s*blend|블렌드\s*모드",
     "card": "재질의 Blend Mode는 4.2부터 [[Render Method]](Dithered·Blended)로 바뀌었어요.", "src": NOTES + "4.2/"},
    {"id": "principled-v2", "since": (4, 0), "pat": r"principled|프린시플|핑크립",
     "card": "Principled BSDF는 4.0에서 칸이 묶음으로 접히고 몇 이름이 바뀌었어요(Specular 등).", "src": NOTES + "4.0/"},
]
for _d in VERSION_DIFFS:
    _d["re"] = re.compile(_d["pat"], re.I)


# --- 조작 규칙표 -------------------------------------------------------------------------------

AX = r"(?:\b(?P<ax>[xyz])\b(?:[\s-]*axis)?|\b(?P<ax2>[xyz])axis\b|\b(?P<zed>zed)\b|(?P<kax>[xyzXYZ])\s*축)"


def _axis(m: re.Match | None) -> str | None:
    if m is None:
        return None
    if m.group("zed"):
        return "Z"
    for g in ("ax", "ax2", "kax"):
        if m.group(g):
            return m.group(g).upper()
    return None


# 규칙 하나: id, topic(단계 이름에 씀), pat(찾을 말, 대소문자 무시), what·keys·menu·say(안내, 우리 말), detect(감지),
# axis(축을 찾으면 감지를 바꿀 조건 종류). say의 {t}는 영상 시각, {ax}는 축.
RULES = [
    # 화면
    {"id": "view-orbit", "topic": "화면 다루기", "pat": r"middle mouse\W+(?:button\W+)?(?:and\s+)?(?:drag|move)|orbit\w*|rotate around (?:the|an|my) (?:scene|object|point|arbitrary)|가운데\s*(?:버튼|휠).{0,15}(?:돌리|회전|드래그)",
     "what": "화면 돌리기", "keys": "가운데 버튼 누른 채 끌기", "menu": "View > Navigation > Orbit",
     "say": "마우스 가운데 버튼(휠)을 누른 채 끌어 화면을 돌려 보세요.", "detect": [["화면", "돌림"]]},
    {"id": "view-zoom", "topic": "화면 다루기", "pat": r"zoom (?:in|out)|wheel of (?:my|your|the) mouse|scroll (?:wheel|in)|휠을?\s*(?:굴|돌|올|내)|줌\s*인",
     "what": "휠로 당기기·밀기", "keys": "휠 굴리기", "menu": "View > Navigation > Zoom In",
     "say": "마우스 휠을 앞으로 굴려 화면을 가까이 당겨 보세요. 뒤로 굴리면 멀어져요.", "detect": [["화면", "확대"]]},
    {"id": "view-pan", "topic": "화면 다루기", "pat": r"shift (?:and |\+ ?)?middle mouse|strafe|\bpan(?:ning)?\b|shift.{0,10}가운데|화면.{0,6}(?:옆으로\s*)?옮기",
     "what": "화면 옆으로 옮기기", "keys": "Shift + 가운데 버튼 끌기", "menu": "View > Navigation > Pan",
     "say": "Shift를 누른 채 가운데 버튼으로 끌면 화면이 옆으로 옮겨져요. 한번 해 보세요.", "detect": [["화면", "옮김"]]},
    {"id": "view-axis", "topic": "화면 다루기", "pat": r"(?:front|side|top|right|back|bottom) (?:ortho\w* )?view|(?:앞|옆|위|정면|측면|윗)\s*(?:면\s*)?(?:뷰|시점|에서\s*보)",
     "what": "앞·옆·위에서 보기", "keys": "넘버패드 1·3·7 또는 화면 오른쪽 위 축 동그라미",
     "menu": "View > Viewpoint", "say": "영상 {t}처럼 화면 오른쪽 위 축 동그라미(X·Y·Z)를 눌러 옆·앞·위에서 보세요.",
     "detect": [["화면", "돌림"]], "partial": True},
    {"id": "view-camera", "topic": "화면 다루기", "pat": r"camera view|numpad 0|zero on the numpad|카메라\s*(?:뷰|시점)",
     "what": "카메라로 보기", "keys": "넘버패드 0", "menu": "View > Cameras > Active Camera",
     "say": "넘버패드 0이나 화면 오른쪽 위 카메라 버튼으로 카메라가 보는 화면을 보세요. 다시 누르면 돌아와요."},
    {"id": "view-persp", "topic": "화면 다루기", "pat": r"perspective and orthographic|orthographic|numpad 5|원근|직교",
     "what": "원근·직교 바꾸기", "keys": "넘버패드 5", "menu": "View > Perspective/Orthographic",
     "say": "넘버패드 5나 오른쪽 위 격자 버튼으로 원근 보기와 직교 보기를 번갈아 보세요."},
    {"id": "emulate-mouse", "topic": "준비", "pat": r"emulate\s*(?:3|three)[\s-]*b?\w*\s*mouse|emulate numpad|에뮬레이트",
     "what": "마우스·넘버패드 흉내 켜기(필요하면)", "keys": "없음", "menu": "Edit > Preferences > Input",
     "say": "가운데 버튼이나 넘버패드가 없으면 [[Edit > Preferences]]의 [[Input]]에서 흉내 칸을 켜요. 있으면 넘어가요."},
    {"id": "object-mode", "topic": "메시 고치기", "pat": r"(?:back|go|return)\w* (?:in)?to object mode|object mode로|오브젝트\s*모드로",
     "what": "물체 모드로 돌아가기", "keys": "Tab", "menu": "없음",
     "say": "Tab을 눌러 [[Object Mode]]로 돌아와요.", "detect": [["모드", "OBJECT"]]},
    {"id": "shading-preview", "topic": "화면 다루기", "pat": r"material preview|rendered (?:view|mode)|머티리얼\s*프리뷰|재질\s*미리\s*보기",
     "what": "재질 미리보기로 보기", "keys": "Z", "menu": "없음",
     "say": "3D 화면 오른쪽 위 둥근 버튼들 가운데 [[Material Preview]]를 눌러 색과 무늬가 보이게 해요."},
    {"id": "statistics", "topic": "화면 다루기", "pat": r"(?:enable|turn on|check)\w* (?:the )?statistics|통계",
     "what": "면 수 보기(Statistics)", "keys": "없음", "menu": "없음",
     "say": "3D 화면 오른쪽 위 [[Overlays]] 칸에서 [[Statistics]]를 켜면 점·면 수가 보여요."},
    # 고르기
    {"id": "select-click", "topic": "고르기", "pat": r"left[\s-]?click to select|click (?:on )?the \w+ (?:again )?to select|클릭해서?\s*선택|눌러\s*골라",
     "what": "물체 눌러 고르기", "keys": "왼쪽 버튼", "menu": "없음",
     "say": "물체를 마우스 왼쪽 버튼으로 눌러 골라 보세요. 주황 테두리가 생겨요."},  # 처음부터 골라져 있으면 감지가 바로 맞아 버림
    {"id": "select-box", "topic": "고르기", "pat": r"box select|drawing a box|박스\s*선택|드래그(?:해서)?\s*선택",
     "what": "끌어서 여러 개 고르기", "keys": "왼쪽 버튼 끌기", "menu": "없음",
     "say": "빈 곳에서 왼쪽 버튼으로 끌어 상자를 그려 물체 여러 개를 한꺼번에 골라 보세요.", "detect": [["고른 물체 수", 2]]},
    {"id": "select-through", "topic": "고르기", "pat": r"\balt[\s-]?click|alt 클릭",
     "what": "겹친 물체 골라 잡기", "keys": "Alt + 왼쪽 버튼", "menu": "없음",
     "say": "다른 물체 안에 묻힌 것은 Alt를 누른 채 눌러 목록에서 골라요."},
    {"id": "select-all", "topic": "고르기", "pat": r"press(?:ing)? a to select all|select (?:all|everything) (?:with|by pressing) a\b|a\s*(?:를|키로)\s*전체\s*선택",
     "what": "모두 고르기", "keys": "A", "menu": "Select > All",
     "say": "A를 누르면 모두 골라지고, Alt + A를 누르면 모두 풀려요.", "detect": [["방금 조작", ["object.select_all", "mesh.select_all"]]]},
    {"id": "deselect-all", "topic": "고르기", "pat": r"alt\s*\+?\s*a\b|deselect (?:everything|all)|전체\s*선택\s*해제",
     "what": "모두 풀기", "keys": "Alt + A", "menu": "Select > None",
     "say": "Alt + A를 눌러 고른 것을 모두 풀어요.", "detect": [["방금 조작", ["object.select_all", "mesh.select_all"]]]},
    # 더하기
    {"id": "add-sphere", "topic": "물체 더하기", "pat": r"uv sphere|유브이\s*스피어|uv\s*구",
     "what": "UV 구 더하기", "keys": "Shift + A", "menu": "Add > Mesh > UV Sphere",
     "say": "Shift + A를 누르고 [[Mesh]] > [[UV Sphere]]를 골라 구를 더해 보세요. 3D 커서 자리에 생겨요.",
     "detect": [["물체 수 늘어남", 1], ["새 물체 꼴", "구"]]},
    {"id": "add-cylinder", "topic": "물체 더하기", "pat": r"\bcylinder\b|실린더|원기둥",
     "what": "원기둥 더하기", "keys": "Shift + A", "menu": "Add > Mesh > Cylinder",
     "say": "Shift + A를 누르고 [[Mesh]] > [[Cylinder]]를 골라 원기둥을 더해 보세요.",
     "detect": [["물체 수 늘어남", 1], ["새 물체 꼴", "원기둥"]], "needs": r"add|shift\s*a|더하|추가|mesh|메쉬|메시"},
    {"id": "add-torus", "topic": "물체 더하기", "pat": r"\btorus\b|토러스|도넛",
     "what": "도넛(Torus) 더하기", "keys": "Shift + A", "menu": "Add > Mesh > Torus",
     "say": "Shift + A를 누르고 [[Mesh]] > [[Torus]]를 골라 도넛 모양을 더해 보세요.",
     "detect": [["물체 수 늘어남", 1], ["새 물체 꼴", "도넛"]], "needs": r"add|shift\s*a|더하|추가|mesh|메쉬|메시"},
    {"id": "add-mesh", "topic": "물체 더하기", "pat": r"\b(?:icosphere|ico sphere|monkey|suzanne|cone|plane)\b|아이코\s*스피어|원뿔|평면",
     "what": "메시 물체 더하기", "keys": "Shift + A", "menu": "Add > Mesh",
     "say": "Shift + A를 누르고 [[Mesh]]에서 영상 {t}에 나온 물체를 골라 더해 보세요.",
     "detect": [["물체 수 늘어남", 1]], "needs": r"add|shift\s*a|더하|추가|mesh|메쉬|메시"},
    {"id": "add-menu", "topic": "물체 더하기", "pat": r"shift\s*\+?\s*a\b|add menu|쉬프트\s*a|추가\s*메뉴",
     "what": "물체 더하기 메뉴 열기", "keys": "Shift + A", "menu": "Add",
     "say": "Shift + A로 [[Add]] 메뉴를 열어요. 3D 화면이면 물체, 노드 화면이면 노드를 더해요. 무엇을 고르는지는 영상 {t}를 봐요."},
    {"id": "cursor-move", "topic": "물체 더하기", "pat": r"3d cursor with shift|shift[\s-]?right[\s-]?click|3d\s*커서.{0,20}(?:옮기|이동)",
     "what": "3D 커서 옮기기", "keys": "Shift + 오른쪽 버튼", "menu": "없음",
     "say": "Shift를 누른 채 오른쪽 버튼으로 누르면 3D 커서(새 물체가 생기는 곳)가 옮겨져요."},
    {"id": "cursor-to-selected", "topic": "물체 더하기", "pat": r"cursor to selected|커서를?\s*선택",
     "what": "3D 커서를 고른 곳으로", "keys": "Shift + S", "menu": "Object > Snap > Cursor to Selected",
     "say": "Shift + S를 누르고 [[Cursor to Selected]]를 골라 3D 커서를 고른 곳으로 옮겨요.",
     "detect": [["방금 조작", "view3d.snap_cursor_to_selected"]]},
    {"id": "origin-set", "topic": "모양 다듬기", "pat": r"set origin|origin to (?:3d cursor|geometry|center of mass)|원점\s*(?:설정|을\s*옮)|오리진",
     "what": "원점 옮기기(Set Origin)", "keys": "없음", "menu": "Object > Set Origin",
     "say": "물체 모드에서 오른쪽 버튼 메뉴의 [[Set Origin]]에서 영상 {t}에 나온 것을 골라요.",
     "detect": [["방금 조작", "object.origin_set"]]},
    # 옮기기·돌리기·크기
    {"id": "move", "topic": "옮기기·돌리기·크기", "pat": r"\bG\b (?:to grab|to move|then|and)|press(?:ing)? G\b|\bG\b키|그랩|\bG\s*(?:를|을)?\s*눌",
     "what": "G로 옮기기", "keys": "G", "menu": "Object > Transform > Move",
     "say": "물체를 고른 채 G를 눌러 마우스로 옮기고 왼쪽 버튼으로 확정해 보세요.",
     "detect": [["방금 조작", "transform.translate"]], "axis": "위치 바뀜",
     "say_axis": "G를 누르고 이어서 {ax}를 누르면 {ax} 방향으로만 움직여요. 옮긴 뒤 왼쪽 버튼으로 확정해 보세요."},
    {"id": "rotate", "topic": "옮기기·돌리기·크기", "pat": r"\bR\b to rotate|press(?:ed|ing)? R\b|\bR\b,? then|R\s*키|\bR\s*(?:를|을)?\s*눌",
     "what": "R로 돌리기", "keys": "R", "menu": "Object > Transform > Rotate",
     "say": "물체를 고른 채 R을 눌러 돌리고 왼쪽 버튼으로 확정해 보세요.",
     "detect": [["방금 조작", "transform.rotate"]], "axis": "회전 바뀜",
     "say_axis": "R을 누르고 {ax}를 누르면 {ax}축으로만 돌아요. 숫자(예: 90)를 치고 Enter로 확정해 보세요."},
    {"id": "scale", "topic": "옮기기·돌리기·크기", "pat": r"\bS\b to scale|press(?:ed|ing)? S\b|scale (?:it |that )?up|\bscale(?= [xyz]\b)|\bS\b,? then|S\s*키|스케일",
     "what": "S로 크기 바꾸기", "keys": "S", "menu": "Object > Transform > Scale",
     "say": "물체를 고른 채 S를 눌러 크기를 바꾸고 왼쪽 버튼으로 확정해 보세요.",
     "detect": [["방금 조작", "transform.resize"]], "axis": "배율 늘어남",
     "say_axis": "S를 누르고 {ax}를 누르면 {ax} 방향으로만 커져요. 숫자를 쳐서 배수를 넣어도 돼요."},
    {"id": "cancel", "topic": "옮기기·돌리기·크기", "pat": r"right click (?:will )?cancel|right click cancels|오른쪽\s*(?:버튼|클릭).{0,10}취소",
     "what": "하던 조작 취소하기", "keys": "오른쪽 버튼 또는 Esc", "menu": "없음",
     "say": "G·R·S 도중에 오른쪽 버튼이나 Esc를 누르면 하던 것이 취소되고 제자리로 돌아와요."},
    {"id": "undo", "topic": "옮기기·돌리기·크기", "pat": r"control z(?:ed)?|ctrl\s*\+?\s*z\b|컨트롤\s*z|되돌리",
     "what": "되돌리기", "keys": "Ctrl + Z", "menu": "Edit > Undo",
     "say": "잘못했으면 Ctrl + Z로 한 단계씩 되돌릴 수 있어요. 한번 눌러 보세요."},
    {"id": "tool-gizmo", "topic": "옮기기·돌리기·크기", "pat": r"move tool|gizmo|기즈모|이동\s*도구",
     "what": "왼쪽 도구 막대의 옮기기 도구", "keys": "없음", "menu": "없음",
     "say": "왼쪽 도구 막대의 [[Move]] 도구를 누르면 화살표 손잡이로 옮길 수 있어요. 다 보면 [[Select Box]]로 돌아와요."},
    {"id": "xray", "topic": "화면 다루기", "pat": r"x-?ray|엑스레이",
     "what": "X-Ray 켜고 끄기", "keys": "Alt + Z", "menu": "없음",
     "say": "Alt + Z(또는 오른쪽 위 X-Ray 버튼)로 물체 뒤까지 비쳐 보이게 켰다 끌 수 있어요."},
    # 메시 고치기
    {"id": "edit-mode", "topic": "메시 고치기", "pat": r"edit mode|tab into edit|press tab|편집\s*모드|에디트\s*모드",
     "what": "편집 모드로 들어가기", "keys": "Tab", "menu": "없음",
     "say": "물체를 고른 채 Tab을 눌러 [[Edit Mode]]로 들어가 보세요.", "detect": [["모드", "EDIT_MESH"]]},
    {"id": "select-vert", "topic": "메시 고치기", "pat": r"vert(?:ex|ices) select|점\s*선택\s*모드|버텍스\s*선택",
     "what": "점 고르기 방식", "keys": "1", "menu": "없음",
     "say": "[[Edit Mode]]에서 1을 누르면 점(꼭짓점)을 고르는 방식이 돼요.", "detect": [["고르기 방식", "점"]]},
    {"id": "select-edge", "topic": "메시 고치기", "pat": r"edge select|선\s*선택\s*모드|엣지\s*선택",
     "what": "선 고르기 방식", "keys": "2", "menu": "없음",
     "say": "[[Edit Mode]]에서 2를 누르면 선(모서리)을 고르는 방식이 돼요.", "detect": [["고르기 방식", "선"]]},
    {"id": "select-face", "topic": "메시 고치기", "pat": r"face select|면\s*선택\s*모드|페이스\s*선택",
     "what": "면 고르기 방식", "keys": "3", "menu": "없음",
     "say": "[[Edit Mode]]에서 3을 누르면 면을 고르는 방식이 돼요.", "detect": [["고르기 방식", "면"]]},
    {"id": "extrude", "topic": "메시 고치기", "pat": r"extrud\w*|익스트루드|돌출",
     "what": "E로 밀어내기", "keys": "E", "menu": "Mesh > Extrude",
     "say": "면이나 점을 고른 채 E를 눌러 밀어내고 왼쪽 버튼으로 확정해 보세요. 영상 {t}를 보며 길이를 맞춰요.",
     "detect": [["방금 조작", ["mesh.extrude_region_move", "mesh.extrude_context_move", "mesh.extrude_region_shrink_fatten"]]]},
    {"id": "inset", "topic": "메시 고치기", "pat": r"\binset\b|인셋",
     "what": "I로 안쪽 면 넣기", "keys": "I", "menu": "Face > Inset Faces",
     "say": "면을 고른 채 I를 누르고 마우스를 움직여 안쪽 테두리를 만든 뒤 왼쪽 버튼으로 확정해 보세요.",
     "detect": [["방금 조작", "mesh.inset"]]},
    {"id": "loop-cut", "topic": "메시 고치기", "pat": r"loop ?cut|ctrl\s*\+?\s*r\b|루프\s*컷",
     "what": "Ctrl + R로 고리 자르기", "keys": "Ctrl + R", "menu": "Edge > Loop Cut and Slide",
     "say": "Ctrl + R을 누르고 노란 미리보기 선이 원하는 방향일 때 눌러 고리를 넣어 보세요. 개수는 영상 {t}를 봐요.",
     "detect": [["방금 조작", "mesh.loopcut_slide"]]},
    {"id": "bevel", "topic": "메시 고치기", "pat": r"ctrl\s*\+?\s*b\b|bevel (?:the )?(?:edge|it)|베벨",
     "what": "모서리 깎기(Bevel)", "keys": "Ctrl + B", "menu": "Edge > Bevel Edges",
     "say": "모서리를 고른 채 Ctrl + B를 누르고 마우스로 폭을 정해 보세요. 휠로 칸 수를 늘려요.",
     "detect": [["방금 조작", "mesh.bevel"]]},
    {"id": "merge", "topic": "메시 고치기", "pat": r"merge (?:at|by|vertices)|\bm\b (?:to merge|then)|병합|머지",
     "what": "점 합치기(Merge)", "keys": "M", "menu": "Mesh > Merge",
     "say": "합칠 점들을 고른 채 M을 누르고 영상 {t}에 나온 방식을 골라 보세요.", "detect": [["방금 조작", "mesh.merge"]]},
    {"id": "delete", "topic": "메시 고치기", "pat": r"\bx to delete|delete (?:the|it|that)|삭제|지워",
     "what": "지우기", "keys": "X", "menu": "Object > Delete",
     "say": "지울 것을 고른 채 X를 누르고 [[Delete]]를 골라요.",
     "detect": [["방금 조작", ["object.delete", "mesh.delete"]]]},
    {"id": "uv-unwrap", "topic": "메시 고치기", "pat": r"uv unwrap\w*|unwrap (?:it|the|your)|smart uv project|언랩|uv\s*펼",
     "what": "UV 펼치기", "keys": "U", "menu": "UV > Unwrap",
     "say": "[[Edit Mode]]에서 면을 모두 고른 채 U를 누르고 [[Unwrap]]을 골라요.",
     "detect": [["방금 조작", ["uv.unwrap", "uv.smart_project"]]]},
    {"id": "triangulate", "topic": "메시 고치기", "pat": r"ctrl\s*\+?\s*t\b|triangulate (?:the )?selected|삼각형으로",
     "what": "면을 세모로 나누기", "keys": "Ctrl + T", "menu": "Face > Triangulate Faces",
     "say": "[[Edit Mode]]에서 면을 고른 채 Ctrl + T를 눌러 세모 면으로 나눠요.",
     "detect": [["방금 조작", "mesh.quads_convert_to_tris"]]},
    # 물체 고치기
    {"id": "shade-smooth", "topic": "모양 다듬기", "pat": r"shade smooth|셰이드\s*스무스|쉐이드\s*스무스",
     "what": "매끈하게 보이기(Shade Smooth)", "keys": "없음", "menu": "Object > Shade Smooth",
     "say": "물체를 고르고 오른쪽 버튼 메뉴에서 [[Shade Smooth]]를 골라 면을 매끈하게 보이게 해 보세요.",
     "detect": [["방금 조작", ["object.shade_smooth", "object.shade_auto_smooth", "object.shade_smooth_by_angle"]]]},
    {"id": "apply-scale", "topic": "모양 다듬기", "pat": r"apply (?:the )?(?:scale|rotation|all transforms)|ctrl\s*\+?\s*a\b|배율\s*적용|스케일\s*적용",
     "what": "배율 적용하기", "keys": "Ctrl + A", "menu": "Object > Apply > Scale",
     "say": "Ctrl + A를 누르고 [[Scale]]을 골라 지금 크기를 배율 1로 굳혀 보세요.", "detect": [["방금 조작", "object.transform_apply"]]},
    {"id": "join", "topic": "모양 다듬기", "pat": r"ctrl\s*\+?\s*j\b|join (?:them|the|these)|합치기|조인",
     "what": "물체 합치기", "keys": "Ctrl + J", "menu": "Object > Join",
     "say": "합칠 물체를 모두 고른 채 Ctrl + J를 눌러 한 물체로 합쳐 보세요.", "detect": [["방금 조작", "object.join"]]},
    {"id": "duplicate", "topic": "모양 다듬기", "pat": r"shift\s*\+?\s*d\b|duplicate|복제",
     "what": "복제하기", "keys": "Shift + D", "menu": "Object > Duplicate Objects",
     "say": "Shift + D로 고른 물체를 복제하고 마우스로 옮긴 뒤 왼쪽 버튼으로 놓아 보세요.",
     "detect": [["물체 수 늘어남", 1]]},
    {"id": "mod-subsurf", "topic": "모디파이어", "pat": r"subdivision surface|subsurf|ctrl\s*\+?\s*[1-3]\b|서브디비전|섭디",
     "what": "Subdivision Surface 붙이기", "keys": "Ctrl + 1", "menu": "Properties > Modifiers > Add Modifier > Generate > Subdivision Surface",
     "say": "물체를 고른 채 Ctrl + 1을 누르면 면을 잘게 나눠 둥글게 하는 모디파이어가 붙어요.", "detect": [["모디파이어", "SUBSURF"]]},
    {"id": "mod-mirror", "topic": "모디파이어", "pat": r"mirror modifier|미러\s*모디파이어|미러를?\s*(?:추가|넣)",
     "what": "Mirror 모디파이어 붙이기", "keys": "없음", "menu": "Properties > Modifiers > Add Modifier > Generate > Mirror",
     "say": "[[Properties]]의 렌치 탭에서 [[Add Modifier]] > [[Generate]] > [[Mirror]]를 골라 보세요.", "detect": [["모디파이어", "MIRROR"]]},
    {"id": "mod-solidify", "topic": "모디파이어", "pat": r"solidify|솔리디파이|솔리드\s*파이|솔리드\s*파일",
     "what": "Solidify 모디파이어 붙이기", "keys": "없음", "menu": "Properties > Modifiers > Add Modifier > Generate > Solidify",
     "say": "[[Add Modifier]] > [[Generate]] > [[Solidify]]로 두께를 붙여 보세요. 값은 영상 {t}를 봐요.", "detect": [["모디파이어", "SOLIDIFY"]]},
    {"id": "mod-bevel", "topic": "모디파이어", "pat": r"bevel modifier|베벨\s*모디파이어",
     "what": "Bevel 모디파이어 붙이기", "keys": "없음", "menu": "Properties > Modifiers > Add Modifier > Generate > Bevel",
     "say": "[[Add Modifier]] > [[Generate]] > [[Bevel]]로 모서리를 나중에도 고칠 수 있게 깎아 보세요.", "detect": [["모디파이어", "BEVEL"]]},
    {"id": "mod-triangulate", "topic": "모디파이어", "pat": r"triangulate modifier|트라이앵귤레이트",
     "what": "Triangulate 모디파이어 붙이기", "keys": "없음", "menu": "Properties > Modifiers > Add Modifier > Generate > Triangulate",
     "say": "[[Add Modifier]] > [[Generate]] > [[Triangulate]]로 원래 면은 두고 세모로 나눠 보이게 해요.", "detect": [["모디파이어", "TRIANGULATE"]]},
    # 재질·출력
    {"id": "material-new", "topic": "색 입히기", "pat": r"new material|material (?:tab|properties)|click (?:on )?new|머티리얼\s*(?:탭|추가|만들)|재질\s*(?:탭|추가|만들)",
     "what": "새 재질 만들기", "keys": "없음", "menu": "Properties > Material > New",
     "say": "[[Properties]]의 재질 탭에서 [[New]]를 눌러 새 재질을 만들어 보세요.", "detect": [["재질 늘어남", 1]]},  # 칸 수는 기본 정육면체가 이미 1
    {"id": "base-color", "topic": "색 입히기", "pat": r"base colou?r|베이스\s*컬러|기본\s*색",
     "what": "기본 색 바꾸기", "keys": "없음", "menu": "Properties > Material > Base Color",
     "say": "재질의 [[Base Color]]를 영상 {t}처럼 바꿔요. 색을 고르거나 다른 노드를 이어요."},
    {"id": "backface-culling", "topic": "색 입히기", "pat": r"back\s?face culling|백페이스\s*컬링",
     "what": "뒷면 숨기기(Backface Culling)", "keys": "없음", "menu": "Properties > Material > Settings",
     "say": "재질 탭 [[Settings]]에서 [[Backface Culling]]의 카메라 칸을 켜요. 5.2에서는 카메라·그림자·라이트 프로브 칸 셋으로 나뉘어 있어요."},
    # ↑ 5.2.5 Material에 use_backface_culling·_shadow·_lightprobe_volume 셋이 있음(11-29 실행으로 확인)
    {"id": "render", "topic": "출력", "pat": r"\bf12\b|render image|렌더(?:링)?\s*(?:해|하)",
     "what": "시험 렌더(F12)", "keys": "F12", "menu": "Render > Render Image",
     "say": "F12를 눌러 카메라로 본 그림을 렌더해 보세요. 새 창은 닫아도 돼요."},
    {"id": "export-fbx", "topic": "출력", "pat": r"export\W+fbx|fbx로\s*내보|\bfbx\b.{0,20}export",
     "what": "FBX로 내보내기", "keys": "없음", "menu": "File > Export > FBX",
     "say": "[[File]] > [[Export]] > [[FBX]]를 열고, 칸 값은 영상 {t}부터 보며 맞춘 뒤 내보내요."},
    {"id": "export-gltf", "topic": "출력", "pat": r"gltf|glb\b|지엘티에프",
     "what": "glTF로 내보내기", "keys": "없음", "menu": "File > Export > glTF 2.0",
     "say": "[[File]] > [[Export]] > [[glTF 2.0]]으로 파일을 내보내 보세요.", "detect": [["방금 조작", "export_scene.gltf"]]},
]
for _r in RULES:
    _r["re"] = re.compile(_r["pat"], re.I)
    if "needs" in _r:
        _r["needs_re"] = re.compile(_r["needs"], re.I)

_CHALLENGE = re.compile(r"pause the video|have a go|quick challenge|new challenge|last challenge|영상을\s*멈추|직접\s*해\s*보세요|과제", re.I)
_AXIS_RE = re.compile(AX, re.I)


# --- 뽑기 ----------------------------------------------------------------------------------

def _joined(segments):
    """자막을 한 줄로 잇고, 글자 자리마다 그 자막의 시각을 찾을 수 있게 시작 자리 목록을 함께 준다."""
    text, starts = "", []
    for t, s in segments:
        starts.append((len(text), t))
        text += s + " "
    return text, starts


def _time_at(starts, pos: int) -> int:
    t = starts[0][1]
    for at, sec in starts:
        if at > pos:
            break
        t = sec
    return t


def extract(segments: list[tuple[int, str]]) -> list[dict]:
    """자막에서 조작과 과제를 시각 차례로 뽑는다. [{kind: "op"|"challenge", rule, at, axis}]"""
    text, starts = _joined(segments)
    found = []
    for rule in RULES:
        for m in rule["re"].finditer(text):
            if "needs_re" in rule and not rule["needs_re"].search(text[max(0, m.start() - 60):m.end() + 20]):
                continue
            axis = None
            if "axis" in rule:
                # 글 조각 끝에서 잘린 낱자를 축으로 읽지 않게 넉넉히 떼어 찾고, 가까운 것만 받는다
                am = _AXIS_RE.search(text[m.start():m.end() + 120])
                axis = _axis(am) if am and am.start() <= m.end() - m.start() + AXIS_REACH else None
            found.append({"kind": "op", "rule": rule, "at": _time_at(starts, m.start()), "pos": m.start(), "axis": axis})
    for m in _CHALLENGE.finditer(text):
        found.append({"kind": "challenge", "at": _time_at(starts, m.start()), "pos": m.start()})
    found.sort(key=lambda f: f["pos"])
    out: list[dict] = []
    for f in found:
        same = [o for o in out if o["kind"] == f["kind"] and f["at"] - o["at"] <= MERGE_SECONDS
                and (f["kind"] == "challenge" or o["rule"]["id"] == f["rule"]["id"])]
        if same:
            if f["kind"] == "op" and f["axis"] and not same[-1]["axis"]:
                same[-1]["axis"] = f["axis"]
            continue
        # 한 자리에 두 규칙이 겹치면(예: 'scale y'가 scale과 다른 것) 앞선 것만
        if f["kind"] == "op" and any(o["kind"] == "op" and o["pos"] == f["pos"] for o in out):
            continue
        out.append(f)
    return out


def _op(found: dict, vid: str) -> dict:
    rule, t = found["rule"], clock(found["at"])
    axis = found.get("axis")
    if axis and "axis" in rule:
        cond = rule["axis"]
        detect = [[cond, axis]]
        say = rule["say_axis"].format(ax=axis, t=t)
        what = f"{rule['what']}({rule['keys']} 다음 {axis})"
    else:
        detect = [list(c) for c in rule.get("detect", [])]
        say = rule["say"].format(t=t, ax="")
        what = rule["what"]
    op = {"what": what, "menu": rule["menu"], "keys": rule["keys"], "say": say, "detect": detect,
          "at": found["at"], "video": at_url(vid, found["at"]), "rule": rule["id"]}
    if rule.get("partial"):
        op["why"] = "도우미는 화면이 돌았는지만 보고, 어느 방향인지는 보지 않아요."
    return op


def _challenge(found: dict, vid: str) -> dict:
    t = clock(found["at"])
    return {"what": f"영상 {t}의 과제 해 보기", "menu": "없음", "keys": "없음",
            "say": f"영상 {t}에서 낸 과제예요. 영상을 멈추고 직접 해 본 뒤 [다음]을 눌러요.",
            "short": f"영상 {t}의 과제를 직접 해 본 뒤 [다음]을 눌러요.",
            "detect": [], "at": found["at"], "video": at_url(vid, found["at"]), "rule": "challenge"}


def _steps(items: list[dict]) -> list[list[dict]]:
    steps: list[list[dict]] = []
    for it in items:
        if steps and steps[-1][-1]["kind"] != "challenge" and len(steps[-1]) < STEP_MAX_OPS \
                and it["at"] - steps[-1][-1]["at"] <= STEP_GAP:
            steps[-1].append(it)
        else:
            steps.append([it])
    return steps


def diff_cards(version, segments: list[tuple[int, str]], since: int = 0, until: int | None = None) -> list[str]:
    """그 구간 자막에 나온 옛 기능의 차이 카드(영상이 그 변경보다 옛 버전이거나 버전을 모를 때만)."""
    text = " ".join(s for t, s in segments if t >= since and (until is None or t < until))
    cards = []
    for d in VERSION_DIFFS:
        old = older_than(version, d["since"])
        if old is False or not d["re"].search(text):
            continue
        head = f"버전 차이(영상 {version_text(version)} → 5.2): " if old else "버전 차이(영상이 5.x 전이면): "
        cards.append(head + d["card"])
    return cards


def build_course(url: str, transcript: str, title: str = "", description: str = "", stage: str = "") -> dict:
    """복사한 자막으로 연습 과정 하나(course.load_course가 읽는 꼴)를 만든다. 조작을 하나도 못 찾으면 ValueError."""
    vid = video_id(url)
    if not vid:
        raise ValueError("YouTube 영상 주소가 아니에요.")
    segments = parse_transcript(transcript)
    if not segments:
        raise ValueError("자막 시각(0:00 꼴)을 찾지 못했어요. 영상의 '스크립트 표시'에서 글을 통째로 복사해 주세요.")
    version = detect_version(title, description, transcript)
    found = extract(segments)
    if not any(f["kind"] == "op" for f in found):
        raise ValueError("자막에서 아는 조작을 찾지 못했어요. 이 영상은 아직 과정으로 바꿀 수 없어요.")
    end = segments[-1][0]
    steps_out = []
    groups = _steps(found)
    for i, group in enumerate(groups):
        start = group[0]["at"]
        until = groups[i + 1][0]["at"] if i + 1 < len(groups) else None
        ops = [_op(f, vid) if f["kind"] == "op" else _challenge(f, vid) for f in group]
        topics = []
        for f in group:
            topic = f["rule"]["topic"] if f["kind"] == "op" else "과제"
            if topic not in topics:
                topics.append(topic)
        stop = clock(until if until is not None else end)
        hints = diff_cards(version, segments, start - 5, until)
        hints.append(f"영상과 화면이 다르면 영상 {clock(start)}~{stop}를 다시 보세요.")
        steps_out.append({
            "label": f"v{i + 1:02d}", "name": f"{' · '.join(topics[:2])} ({clock(start)}~)",
            "goal": f"영상 {clock(start)}~{stop}에서 한 것을 내 화면에서도 해 봤다.",
            "explain": "이 단계는 영상 자막에서 자동으로 뽑았어요. 값·위치는 영상을 보고 맞춰요.",
            "ops": ops, "links": [], "hints": hints, "done": [],
            "video": {"url": at_url(vid, start), "at": start},
        })
    ops_all = [o for s in steps_out for o in s["ops"]]
    checked = sum(1 for o in ops_all if o["detect"])
    found_ops = sum(1 for f in found if f["kind"] == "op")
    sparse = found_ops < SPARSE_PER_MINUTE * max(end, 60) / 60
    course = {
        "id": f"yt-{vid}", "name": (title.strip() or f"영상 {vid}")[:60],
        "summary": f"영상으로 만든 과정 · 도우미가 확인하는 조작 {checked}/{len(ops_all)}개 · 영상 {version_text(version)}"
                   + (" · 자막에서 뽑은 조작이 적어요. 영상 대부분은 직접 보며 따라 해요" if sparse else ""),
        "level": "영상", "stage": stage,
        "source": {"url": f"https://www.youtube.com/watch?v={vid}", "video_id": vid, "title": title.strip(),
                   "version": version_text(version)},
        "auto": {"checked": checked, "total": len(ops_all), "sparse": sparse},
        "sections": [{"name": "영상 따라 하기", "steps": steps_out}],
    }
    for o in ops_all:
        o.setdefault("short", _short(o["say"]))
    problems = check_course(course)
    if problems:
        raise ValueError("; ".join(problems))
    return course


def _plain(text: str) -> str:
    return text.replace("[[", "").replace("]]", "")


def _short(say: str) -> str:
    """대화창에 보일 한 문장(74자 안). 긴 안내는 [자세히]에 그대로 보인다."""
    if len(_plain(say)) <= SHORT_MAX:
        return say
    first = re.split(r"(?<=요\.)\s", say)[0]
    return first if len(_plain(first)) <= SHORT_MAX else "영상을 보며 이 조작을 해 본 뒤 [다음]을 눌러요."


def check_course(course: dict) -> list[str]:
    """scripts/build_courses.py와 같은 검사: 조건 꼴, 대화창 글 길이·끝맺음, 이름표 겹침."""
    problems, labels = [], set()
    for section in course["sections"]:
        for step in section["steps"]:
            if step["label"] in labels:
                problems.append(f"{step['label']}: 이름표 겹침")
            labels.add(step["label"])
            for op in step["ops"]:
                shown = _plain(op.get("short") or op["say"])
                if len(shown) > SHORT_MAX:
                    problems.append(f"{step['label']}: 대화창 글 {len(shown)}자 {op['what']!r}")
                if not shown.rstrip().endswith(("요.", "요", "요!", "요?")):
                    problems.append(f"{step['label']}: 동사로 끝나지 않음 {op['what']!r}")
                for kind, value in op["detect"]:
                    p = condition_problem(kind, value)
                    if p:
                        problems.append(f"{step['label']}: {p}")
    return problems


def report(course: dict) -> str:
    """사람이 읽는 요약: 단계·조작·감지 여부."""
    lines = [f"{course['name']} ({course['source']['version']}) — {course['summary']}"]
    for step in course["sections"][0]["steps"]:
        lines.append(f"\n{step['label']} {step['name']}")
        for op in step["ops"]:
            mark = "✓" if op["detect"] else "?"
            lines.append(f"  {mark} {clock(op['at'])} {op['what']}  {op['detect'] or ''}")
        for h in step["hints"][:-1]:
            lines.append(f"  ! {h}")
    return "\n".join(lines)
