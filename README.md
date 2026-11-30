# Blender 첫걸음 도우미 v2

Blender 5.2를 처음 쓰는 한국어 사용자에게, 지금 작업 상태에 맞는 다음 조작을 공식 설명서 근거와 함께 알려 주는 도우미.
무엇을 왜 만드는지는 [PLAN.md](PLAN.md), 할 일은 [BACKLOG.md](BACKLOG.md), 한 일은 [CHANGELOG.md](CHANGELOG.md).

## 폴더

| 폴더 | 하는 일 |
|---|---|
| `bench/` | 검수대. 가상 화면에서 진짜 Blender 창을 띄워 답대로 키·메뉴를 눌러 보고 장면을 검사한다 |
| `engine/` | 답 엔진 |
| `app/` | 도우미 창 |
| `addon/` | Blender 애드온(F10, 작업 상태 읽기) |
| `content/` | 검수 문항, 답 카드, 바로잡기 표(설명서 원문은 `data/`, git 밖) |
| `scripts/` | 환경 준비(`setup_cloud.sh`) |

## 시작

```sh
sudo ./scripts/setup_cloud.sh   # Blender 5.2.5, Xvfb, OCR, uv 환경, data/
uv run pytest                   # 빠른 시험
uv run pytest -m blender        # Blender를 실제로 띄우는 시험
```

## 설치와 사용 (Mac·Windows)

준비: Blender 5.2, [uv](https://docs.astral.sh/uv/), 이 저장소. 키는 저장소 맨 위 `.env`에 `BT_ANTHROPIC_API_KEY=...`, `OPENAI_API_KEY=...`로 둔다(도우미 창이 켜질 때 읽음).

```sh
uv sync
uv run python -m app.install            # Blender가 기본 자리에 있을 때
uv run python -m app.install --blender "/Applications/Blender.app/Contents/MacOS/Blender"          # Mac, 다른 자리
uv run python -m app.install --blender "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"  # Windows
```

설치 명령은 애드온을 Blender 사용자 확장 폴더(`.../5.2/extensions/user_default/blender_tutor`)에 복사하고, 옆에 `config.json`(자리 번호·비밀 글자·도우미 창 켜는 명령)을 적고, Blender를 화면 없이 띄워 애드온을 켠 뒤 환경 설정을 저장한다. 저장소 폴더를 옮기면 다시 실행한다.

쓰기:

1. Blender를 켜고 막히면 **F10**. 도우미 창이 없으면 켜지고(처음은 몇 초), 지금 작업 상태가 함께 간다.
2. 질문을 쓰고 **Enter**(줄 바꿈은 Shift+Enter). 답 아래 설명서 주소는 눌러서 연다.
3. 따라 해 보고 **해결됐어요 / 안 됐어요**를 누른다. 기록은 Mac `~/Library/Application Support/BlenderTutor/feedback.jsonl`, Windows `%APPDATA%\BlenderTutor\feedback.jsonl`.
4. **Esc**로 창을 숨기면 화면 오른쪽 아래 파란 ? 아이콘이 남는다. 누르면 다시 뜬다. 끝내기는 아이콘 오른쪽 클릭.

이어서 묻는 질문은 앞 3개 문답을 함께 보고, 다른 .blend 파일을 열고 F10을 누르면 대화를 새로 시작한다. 도우미 창 기록은 임시 폴더의 `blender_tutor_app.log`.

## 따라 하기(연습 과정)

3D 화면 머리줄 오른쪽 **따라 하기 ▼**에서 과정(단순한 검·둥근 방패)을 고른다. 지금 할 조작이 3D 화면 아래 카드에 뜨고, 그 조작을 하면 저절로 다음 안내로 넘어간다. 감지할 수 없는 조작(색 고르기 등)은 머리줄 **다음**을 누른다. 단계가 끝나면 카드가 주황색으로 바뀌고 머리줄에 **네, 다음 단계로 / 아직**이 뜬다. 진행은 .blend 파일에 저장되어 다시 열면 이어 한다. 자세한 설명·자주 막히는 곳·설명서 링크는 머리줄의 ? 단추나 사이드바(N) '도우미' 탭.

과정 원본은 `content/courses/*.yaml`. 고친 뒤 `uv run python scripts/build_courses.py`로 애드온이 읽는 JSON을 만들고, `uv run python scripts/practice_walk.py sword`로 가상 화면 Blender에서 맞는 절차·틀린 절차를 따라 해 본다(과정 하나 약 10분, API 비용 없음).
