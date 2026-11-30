# v1(`rag_blender_tutor`) 따라 하기 UX 지적 대조표

- 조사 대상(읽기 전용): Mac `rag_blender_tutor`의 UX 티켓(`.scratch/mvp-roundtrip/issues/` 13·17·18·26·27·32·36·45·47·50·51·52), 계획·ADR 문서(`docs/adr/0001-*.md`, `docs/plan/09-*.md`, `docs/plan/11-*.md`), 과정 파일 주석(`courses/{_common,sword,shield}.yaml`), `HISTORY.md`(1-5561줄), UI·과정 관련 git 커밋. 평가·채점·질문 폴더(`bench`, `results`, `eval`, 질문 목록 등)는 열지 않았다.
- 대조 기준(v2): `blender_tutor` `main` 최신 + `overlay/polish-1130` (PR #16·#17·#18 및 이번 마무리 반영 시점).
- 1번 표의 남은 항목은 모두 **발표 뒤**로 분류했다.

## 1. v2에서 아직 안 고쳐짐 (발표 뒤)

| 지적 내용 | v1 근거(파일·줄 또는 커밋) | v2 해당 코드 위치 | 상태 |
|---|---|---|---|
| "어디 있어요?" 화면 위치 표현 일관성·접힌 칸(예: `데이터` 안 `메시`, 셰이딩 팝오버, `Toggle X-Ray`) 위치 표 부재 | `issues/45-화면-위치-표.md:10-23`, `HISTORY.md:4314-4335 [511],[513],[515]` | `engine/prompts/answer_system.md:15,21` (추측 금지 규칙만 있고 공통 화면 위치 표 없음; 일부만 `app/targets.py`·`spotlight`로 보완) | 발표 뒤 |
| Windows에서 다른 앱 → Blender 복귀 시 오버레이 깜빡임, `Win+E` 튀어나옴, 다중 모니터·Mac 전체 화면 따라가기 미검증 | `issues/47-Windows-다른-프로그램에서-돌아올-때-깜빡임.md:5-17`, `issues/26-도우미-창-왕복.md:57`, `issues/32-검-따라-하기-검수.md:28`, `HISTORY.md:2795 [312]`, `2806 [313]` | `app/screen.py:168-207`, `app/overlay.py`, `app/macapi.py:60-84` (v2에서 Mac 클릭 붙잡기·Windows 훅 미적용, 실화면 미검증) | 발표 뒤 |
| 첫 글자 전(20초)과 조각 사이(5초) 스트리밍 타임아웃 분리 | `HISTORY.md:4592-4625 [560]-[563]`, `4986 [617]` | `engine/answer.py:208-237` (기본 타임아웃 사용) | 발표 뒤 |
| 답 엔진의 한국어 괄호 뒤 조사 자동 교정(`korean_particles`)·중복 조사(`X-Ray를 토글(…)를`)·단순 인사 근거 필터링 부재 | `issues/50-답-속-이름-꼴을-자연스럽게.md:16-17,31`, `HISTORY.md:1342-1343 [132]`, `3160-3220 [353]-[357]` | `engine/answer.py:79-99,208-239` (조사 교정·인사 분기 없음; 단 근거 줄은 본문 밖 칩으로 분리) | 발표 뒤 |
| 오버레이 질문 칸(`Ask`)의 `Shift+Enter` 여러 줄 입력 미지원 | `issues/51-답-기다리는-동안-단계-보이기.md:29`, `HISTORY.md:4983-4987 [617]` | `app/overlay.py` (`AskEdit` 한 줄 입력; 예전 채팅 창 `app/window.py:77-88`만 `ChatInput` 여러 줄 지원) | 발표 뒤 |
| 다 마친 `.blend` 파일을 다시 열 때 "이어 할까요?" 대신 새 과정 제안·과정 변경 덮어쓰기 확인 물음 부재 | `issues/18-진행-관리-진행-기록-저장과-이어-하기.md:14,16,28,31`, `issues/27-도우미-창에-연습-과정-연결.md:38,48,50` | `addon/blender_tutor/practice.py` (`complete=True` 그대로 복원, 과정 덮어쓰기 확인 없음) | 발표 뒤 |
| 자동 감지 경계 오탐·미탐(코등이 전체 `S` 통과, 이미 `OBJECT` 모드일 때 통과, `Zoom to Mouse Position` 켜짐 시 확대→전체 오탐, Mac `F9` 미디어 키) | `issues/32-검-따라-하기-검수.md:23,26`, `HISTORY.md:4350-4356 [519]` | `addon/blender_tutor/course.py:67-85,117-156`, `content/courses/sword.yaml` | 발표 뒤 |
| `README.md`의 OS 권한·전송 자료 세부 설명 및 Mac 이동식 볼륨 차단·API 키 누락 시 친절한 오류 안내 | `docs/plan/09-내놓기-전-마무리.md:14-27`, `issues/48-README에-권한과-보내는-자료-설명.md`, `HISTORY.md:2823-2834 [315]-[316]`, `5218-5227 [654]` | `README.md:25-45` (설치·사용 설명은 있으나 권한별 세부 설명 없음), `app/window.py:286-287` (`type(error).__name__` 원문 노출) | 발표 뒤 |

## 2. v2에서 이미 고쳐짐

| 지적 내용 | 고친 PR 또는 코드 위치 |
|---|---|
| 오버레이 질문 대기 중 진행 단계·경과 시간 표시(`app/window.py`의 `stage()` 연결, `issues/51`, `HISTORY.md [613]-[617]`) | `overlay/polish-1130` (D078): `app/window.py` (`Bridge.stage_changed`, `_show_stage` 경과 초), `app/__main__.py` (`connect_overlay`), `app/overlay.py` (`Log.set_stage`·`refresh_waiting`, `Overlay.show_stage`) |
| 감지 없는 조작에서 오버레이 대화창에 "다 되면 [>]를 눌러 주세요" 수동 넘김 안내 항상 표시(`issues/32:24`, `HISTORY.md [55]`) | `overlay/polish-1130` (D078): `addon/blender_tutor/hud_style.py` (`MANUAL_NEXT_HINT`), `addon/blender_tutor/outside.py` (`practice_view` `manual`), `app/overlay.py` (`Dialog.manual_hint`) |
| 한글 입력(IME) 상태에서 단축키가 안 먹는 문제에 대한 한/영 전환 안내(`HISTORY.md [515]-[516],[519]`) | `overlay/polish-1130` (D078): `app/macapi.py` (`is_korean_input_source` Carbon TIS), `addon/blender_tutor/hud_style.py` (`IME_KOREAN_HINT`), `app/overlay.py` (`is_alpha_shortcut`, `Dialog.ime_hint`) |
| 단계 끝 물음("됐나요?")이 뜬 뒤 `Cmd+Z`/`Ctrl+Z` 등으로 조건이 깨지면 물음 자동 회수(`issues/13:30`, `issues/17:15`) | `overlay/polish-1130` (D078): `addon/blender_tutor/course.py` (`Progress._asking_still_met`, `_rewind_for_unask`, `on_state` `asking` 재검사) |
| 에디트 모드 `Assign` 직후 주황 선택 덧칠 때문에 재질 색 변화가 안 보이는 점(`Tab`으로 `Object Mode` 확인) 안내(`HISTORY.md [509],[526]`) | `overlay/polish-1130` (D078): `content/courses/{sword,shield}.yaml` (`Assign` 안내·자주 막히는 곳·`확인 안내`), `scripts/build_courses.py` (`check_note`), `app/overlay.py` (`Dialog.show_practice`) |
| 깨진 진행 JSON 복구 예외 처리 및 과정 단계 변경 시 가장 가까운 단계 복원(`issues/18:17,32-33`) | `overlay/polish-1130` (D078): `addon/blender_tutor/practice.py` (`restore` 예외 처리), `addon/blender_tutor/course.py` (`Progress.__init__` `step_label` 매칭·가장 가까운 단계 클램프) |
| Mac 한글 IME 조합 중 `Enter` 끝 글자 누락 방지(`HISTORY.md [617]`) | `overlay/polish-1130` (D078): `app/overlay.py` (`AskEdit` IME 조합 확정 후 전송), `tests/test_overlay.py` |
| 뒤로 간 단계에서 장면 조건 재검사(`Cmd+Z` 시 배지 해제, 다시 해내면 자동 넘김 없이 "됐어요 ✓" + `[>]` 대기, `issues/17:33`) | PR #17 (`efa6a2a`) + `overlay/polish-1130` (D078): `addon/blender_tutor/course.py` (`_met_revisit`, `revisit_state`), `addon/blender_tutor/hud_style.py` (`ALREADY_MET`, `REVISIT_DONE`), `app/overlay.py` (`Dialog.done_badge` 카드 안쪽 배치) |
| 답 끝에 붙은 근거 링크를 본문 밖 칩·읽기 쉬운 제목 말풍선으로 분리(`HISTORY.md [132]`) | PR #17 (`efa6a2a`) + `overlay/polish-1130` (D078): `app/overlay.py` (`split_answer_refs`, `ref_title_and_path`, `RefChip`, `RefBubble` 공식 5.2 설명서 열기) |
| 대화 스트립을 배경 판 없는 말풍선 형태·문장 단위 요약(`...` 금지)·대화 숨기기 버튼(`message-off`)과 주황 점으로 정비(`D077`·`D078`) | PR #17 (`efa6a2a`) + `overlay/polish-1130` (D078): `addon/blender_tutor/hud_style.py` (`LOG_BG`·`LOG_Q_BG`·`LOG_OLD_*`·`LOG_SHADOW`), `app/overlay.py` (`ChatBubble`, `Log`, `summarize_answer`, `Dialog.chat_toggle`, `overlay.json` `chat_hidden`) |
| 커리큘럼 완료(`✓`) 단원 다시 하기 및 위 커리큘럼 카드와 아래 따라 하기 카드 단원 동기화 | PR #17 (`efa6a2a`): `addon/blender_tutor/curriculum_map.py:95-128`, `addon/blender_tutor/curriculum.py:106-130,208-226`, `app/overlay.py` (`[▶ 다시 하기]` 및 양방향 동기화) |
| 열린 Blender 메뉴 주황 테두리 숨김·경로 단계별 정확 일치 강조·잘못 연 메뉴 0.2초 회피 및 3D 기즈모·헤더 회피·선택 모드(1·2·3)·Mac 넘버패드 메뉴 안내 | PR #17 (`efa6a2a`) + `overlay/polish-1130` (D078): `addon/blender_tutor/spotlight.py` (`_exact_label_match`, `_is_menu_step_target`, `menu_chain`), `addon/blender_tutor/practice.py` (`NUMPAD_MENUS`, `mac_numpad_note`, `point_for`, `_pointer_anchor`), `addon/blender_tutor/outside.py` (`highlights`, `_menu_fields`), `app/overlay.py` (`view3d_reserved_rects`, `header_rect`, `place_buddy`, `Layer` 0.2초 회피) |
| 3D 화면 속 면·점·오브젝트 대상(예: 원기둥 윗면)을 직접 가리키고 화면 밖이면 안내 끝 줄 숨김 | PR #17 (`efa6a2a`): `addon/blender_tutor/point3d.py`, `addon/blender_tutor/outside.py`, `app/overlay.py` (`view3d_utils.location_3d_to_region_2d` 투영) |
| 사용자가 도우미 창을 직접 끌어서 옮기고 자리를 기억(`issues/26:41,58`, `HISTORY.md:411 [47]`) | PR #16 (`a96c4d3`): `app/overlay.py:69-153,777-844,1652-1686` (`DragHandle`, `dialog_spot`, `overlay.json` 비율 저장, 두 번 눌러 기본 자리 복귀) |
| 쓰지 않을 때 구석 작은 둥근 아이콘으로 접고 픽셀아트 캐릭터가 누를 곳을 가리키기(`issues/52:11-15`) | PR #3·#6·#16: `app/overlay.py:465-775` (`Folded` 주황 3px 고리·등장 맥박·미세 움직임, `Layer` 픽셀 캐릭터와 주황 테두리 가리키기) |
| 단축키를 둥근 어두운 상자·주황 밑줄 입체 키캡으로 표시 | PR #16 (`a96c4d3`): `app/overlay.py:275-368` (`paint_keycap`, `keycap_html`, `Keycap`) |
| 버튼 클릭 후 Blender로 키보드 초점 자동 복귀(`HISTORY.md:269-274 [31],[55]`) | `app/overlay.py:1636-1643,1687-1692`, `app/macapi.py:121-153`, `app/screen.py:293-305` (`NON_ACTIVATING` 패널 + `give_back()`) |
| Mac 단축키 표시 차이(`Ctrl`→`⌘`, `HISTORY.md:4302 [509]`) | `addon/blender_tutor/practice.py:381-398` (`mac_keys`가 macOS에서 `Ctrl +`를 `⌘ +`로 변환) |
| `[했어요]` 제거 및 조작 단위 `[◀]`/`[▶]` 이동·상단 고정 카드 단순화(`issues/27:31`, `issues/32:24`, `HISTORY.md:487-501 [55]`) | `addon/blender_tutor/course.py:375-410`, `addon/blender_tutor/practice.py:759-778`, `app/overlay.py:947-980` (대화창엔 짧은 지시·아이콘 버튼만, 긴 설명·조작 목록은 `[전구]` 자세히 카드로 분리) |
| `S`·`G`·화면 끌기 확정 전 조기 감지 방지(`issues/27:58-59`, 커밋 `dddf40b`) | `addon/blender_tutor/practice.py:239-240` (`modal_operators` 기반 `busy`), `addon/blender_tutor/course.py:317` |
| 조작 도중 단계 끝 물음 끼어듦 방지 및 단계 끝 중복 문구 제거(`issues/27:59`, `issues/32:27`, 커밋 `483e3a2`) | `addon/blender_tutor/course.py:318-355` (모든 `ops`를 마친 뒤 `self.operation is None`일 때만 `asking`), `app/overlay.py:955-956` (`S.CHECK = "됐나요?"`) |
| `배율 그대로`·`위치 바뀜`·`고른 면 수`·`새 물체 꼴`·`닿음`·`glTF2_post_export_callback`·`화면` 시점 감지(`issues/17:26`, `issues/27:41,60-61`, `issues/32:26-27`, `issues/36:18`) | `addon/blender_tutor/course.py:42-156`, `addon/blender_tutor/practice.py:135-145,169-240`, `addon/blender_tutor/__init__.py:25` |
| Blender 화면 언어에 맞춘 `[[메뉴 이름]]` 자동 치환 및 마크다운 기호 제거(`issues/32:22,42`, `HISTORY.md:1446 [142]`) | `addon/blender_tutor/practice.py:370-398` (`pgettext_iface` 기반 `ui_name`), `app/overlay.py:1053` (대화 띠에서 `#`·`**`·`` ` `` 제거) |
| Alt+Tab·최소화·Dock 클릭 시 Z-order 깜빡임 방지 및 Mission Control 분리(`issues/26:24,39,58`, 커밋 `6323ee4`·`5e416ff`) | `app/window_rules.py:29-47`, `app/macapi.py:111-135`, `tests/test_overlay.py:264-290,408-424` |
| 검·방패 과정 검수 반영(공통 준비 언어 확인 제거, 방패 참고값·손잡이·장식 치수, 검 칼끝 3번 면 선택·빈 재질 칸 제거·크기 확정/모서리 이유, `숫자패드 .` 안내, `issues/32`·`issues/36`) | `content/courses/{common,sword,shield}.yaml`, `addon/blender_tutor/courses/*.json` |
| 실무 커리큘럼 지도 및 YouTube 자막 기반 연습 과정 만들기(`HISTORY.md:1617-1621 [162]`) | `addon/blender_tutor/curriculum.json`, `addon/blender_tutor/curriculum_map.py`, `addon/blender_tutor/video_course.py` |
| 작업 상태 기반 답 스트리밍, 최근 3쌍 기억, 마크다운 링크 클릭 열기(`issues/26:15-17,42`) | `app/chat.py:13,27-43,64-66`, `app/window.py:275-307`, `app/overlay.py:1112-1114` |

## 3. 해당 없음

| 지적 내용 | v2 구조에서 안 맞는 이유 한 줄 |
|---|---|
| v1 단일 채팅 창 안의 "연습 과정 선택/진행 카드 + 단계 ▼ 드롭다운 + 단계 구분선" 배치(`issues/27:11,31`, `issues/32:35`) | v2는 채팅 창 대신 Blender 위 분리 오버레이(하단 대화창·질문 칸·대화 띠·`☰` 커리큘럼 카드·`전구` 자세히 카드)를 쓴다. |
| v1의 `.blend` 저장 시점 vs 실시간 이중 기록(`저장 때` 불일치 확인 물음, `issues/27:13,34`) | v2는 진행을 별도 앱 JSON이 아니라 `.blend` 장면 속성(`context.scene[PROP]`)에 직접 저장해 파일과 진행이 항상 함께 움직인다. |
| v1의 다중 Blender 창별 독립 `ProgressManager` 및 뒤 창 알림 큐(`issues/27:16,35,49`) | v2는 Blender 1창 기준(`app/window_rules.py:3`, `CHANGELOG.md` 11-30)으로 설계하고 다중 Blender 창은 명시적으로 제외했다. |
| v1의 트레이 아이콘 메뉴·파란 동그라미 설치 안내(`issues/26:22-25,60`) | v2는 트레이 대신 Blender 3D 화면 구석의 접힌 동그라미(`Folded`)를 쓰고 Blender 종료 시 도우미도 함께 종료한다(`app/__main__.py:43-47`). |
| v1의 Windows `--blur` 효과·창 모서리 24px 대각선 리사이즈(`issues/26:19,56,58`) | v2 오버레이 대화창은 폭을 3D 화면에 자동 맞추는 고정 폭 HUD(`Dialog.fit`)라 사용자 리사이즈 창이 아니다. |
| v1의 Mac 손쉬운 사용 클릭 엿듣기(`watch_clicks`)·독립 `.app` 묶음 서명·`SkyLight` 비공개 API(`HISTORY.md:2780-2835 [312]-[316]`) | v2는 권한 팝업과 비공개 API 의존을 피하기 위해 클릭 붙잡기·`SkyLight`를 의도적으로 가져오지 않았다(`CHANGELOG.md` 11-30). |
| v1의 채팅 창 하단 `▸ 근거 n개` 접이식 카드·답변 아래 연습 과정 3개 자동 추천(`HISTORY.md:1339 [132]`, `issues/27:23`) | v2는 근거를 대화 띠 오른쪽 아래 링크 칩/말풍선(`RefChip`·`RefBubble`)으로 옮겼고, 과정 탐색은 `☰` 커리큘럼 나무 구조로 통합했다. |
| v1의 `Esc` 키로 도우미 창에서 Blender로 포커스 복귀(`issues/26:14,38`) | v2는 대화창·카드·동그라미가 처음부터 비활성 패널(`NON_ACTIVATING`)이라 클릭해도 Blender에서 초점이 떠나지 않는다. |
| v1의 `by_sentence` 문장 단위 강제 줄바꿈(`issues/36:19,30`) | v2 대화창은 74자 2줄 이내 짧은 지시(`short`)만 보이고 긴 설명은 자세히 카드에 나누어 표시한다. |
| v1의 채팅 입력 시 0.5초 `/wants` 폴링으로 인한 설정 읽기 멈춤(`HISTORY.md:2471-2493 [271]-[273]`) | v2 애드온은 `/wants` 폴링 없이 질문(`addon/blender_tutor/outside.py:309-315`)·F10(`addon/blender_tutor/__init__.py`) 시점에만 작업 상태를 읽어 보낸다. |
| v1의 연습 과정 카드 우상단 호버 `X` 버튼·문서 기반 `ko.po` 사전 빌드(티켓 20·38·49) | v2는 카드 닫기(`×`)·접기(`⌄`) 아이콘 버튼을 고정 노출하고, 과정 메뉴 이름은 Blender 내장 `pgettext_iface`로 실시간 읽는다(`addon/blender_tutor/practice.py:373-378`). |
