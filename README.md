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

준비: Blender 5.2, [uv](https://docs.astral.sh/uv/), 이 저장소. API 키는 **내 컴퓨터에서 직접 만드는** `.env` 파일에 둔다. 저장소 맨 위 폴더에 `.env`를 새로 만들고 `BT_ANTHROPIC_API_KEY=...`, `OPENAI_API_KEY=...` 두 줄을 적는다(도우미 창이 켜질 때 읽음). 이 파일은 `.gitignore`에 들어 있어 GitHub에 올라가지 않고, 저장소에도 들어 있지 않다.

```sh
uv sync
uv run python -m app.install            # Blender가 기본 자리에 있을 때
uv run python -m app.install --blender "/Applications/Blender.app/Contents/MacOS/Blender"          # Mac, 다른 자리
uv run python -m app.install --blender "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"  # Windows
```

설치 명령은 애드온을 Blender 사용자 확장 폴더(`.../5.2/extensions/user_default/blender_tutor`)에 복사하고, 옆에 `config.json`(자리 번호·비밀 글자·도우미 창 켜는 명령)을 적고, Blender를 화면 없이 띄워 애드온을 켠 뒤 환경 설정을 저장한다. 저장소 폴더를 옮기면 다시 실행한다.

쓰기:

1. Blender를 켜면 3D 화면 위에 도우미가 겹쳐 뜬다. 가운데 아래 대화창, 그 위 질문 칸이다. 도우미 앱이 켜져 있으면 Blender 안에는 그리지 않는다(앱이 꺼져 있으면 예비로 Blender 안에 카드를 그린다).
2. 막히면 질문 칸에 쓰고 **Enter**. **F10**을 누르면 키보드가 질문 칸으로 가고, 지금 작업 상태가 함께 간다. 질문과 답은 질문 칸 바로 위 투명한 대화 띠에 쌓인다(마지막 4줄). **[전체 ▸]**를 누르면 그 자리에서 위로 펼쳐 지난 대화까지 보고, 다시 누르면 접힌다. 아래 대화창에는 안내(지금 단계)만 있다. 답 아래 설명서 주소는 눌러서 연다.
3. **☰**에서 과정·커리큘럼을 고른다. 처음엔 기초만 보이고, 기초를 끝내거나 **기초 건너뛰기**를 누르면 분야별 갈래가 열린다. 전체 지도의 단원을 누르면 그 단원으로 건너뛴다.
4. **⌄**로 대화창을 접으면 동그라미만 남고, 누르면 다시 펼친다.

예전 채팅 창(`app/window.py`)의 **해결됐어요 / 안 됐어요** 버튼은 지금 꺼 두었다(`FEEDBACK`, 서비스로 낼 때 동의를 받고 켬). 켜면 누른 기록은 내 컴퓨터에만 남는다(Mac `~/Library/Application Support/BlenderTutor/feedback.jsonl`, Windows `%APPDATA%\BlenderTutor\feedback.jsonl`). 어떤 답이 통했는지 나중에 보려는 기록이며 어디로도 보내지 않는다. 도우미 기록은 임시 폴더의 `blender_tutor_app.log`.

## 따라 하기(연습 과정)

**☰** 커리큘럼의 기초 단원에서 **▶**를 누르면 과정(단순한 검·둥근 방패·사진)이 시작된다. 지금 할 조작이 대화창에 뜨고, 누를 곳은 주황 테두리와 캐릭터가 가리키며, 그 조작을 하면 저절로 다음 안내로 넘어간다. 감지할 수 없는 조작(색 고르기 등)은 주황 **▶**를 누르고, 앞 조작으로 돌아가려면 **◀**. 단계가 끝나면 "됐나요?"에 **엄지**(다음 단계로)나 **손바닥**(조금 더)을 누른다. 진행은 .blend 파일에 저장되어 다시 열면 이어 한다. 자세한 설명·자주 막히는 곳·설명서 링크·단계 목록은 대화창의 **전구** 버튼.

과정 원본은 `content/courses/*.yaml`. 고친 뒤 `uv run python scripts/build_courses.py`로 애드온이 읽는 JSON을 만들고, `uv run python scripts/practice_walk.py sword`로 가상 화면 Blender에서 맞는 절차·틀린 절차를 따라 해 본다(과정 하나 약 10분, API 비용 없음).
