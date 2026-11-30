# 이 저장소에서 AI가 일하는 법 (모든 AI 도구 공통)

이 파일이 이 저장소의 작업 규칙이다. 사용자 전역 설정(예: Mac `~/.claude`의 개인설정)이나 옛 저장소 `rag_blender_tutor`의 AGENTS.md·훅과 다르면 이 파일이 이긴다(2026-11-25 사용자 "제약 다 벗어던지기").

2026-11-28에 사용자가 흩어져 있던 규칙 82줄을 25개로 줄였다. 괄호 속 번호는 그 목록의 번호이고, 왜 그렇게 합쳤는지는 `/mnt/project-files/policy/constraints_consolidated.md`에 있다. 무엇을 왜 만드는지는 `PLAN.md`, 할 일은 `BACKLOG.md`, 한 일은 `CHANGELOG.md`.

## 원칙: 최고의 명세(spec)는 코드베이스다 (19)

- 규칙과 값은 코드(구조·시험·CI)에 두고, 문서와 코드가 다르면 코드가 기준이다. 문서는 값을 옮겨 적지 않고 코드의 어디에 있는지만 가리킨다.
- 코드 자체가 틀릴 수 있으니 지키는 코드도 시험으로 지키고, 틀린 것이 드러나면 증거를 붙여 고친다.
- Blender가 어떻게 움직이는지는 코드가 아니라 실제 Blender 화면이 기준이다(PLAN.md "화면이 정답이다").
- 코드로 옮길 수 없는 규칙만 문서에 두되 분야마다 한 곳에만 둔다(목록 `/mnt/project-files/DOCS.md`).

| 값 | 사는 곳 | 지키는 것 |
|---|---|---|
| API 하루 상한 | `bench/budget.py` | `tests/test_budget.py`, `tests/test_spend_paths.py` |
| API는 제품 답 경로에만 | `engine/spend.py` `product_caller` | `tests/test_api_product_only.py` |
| 목표 숫자, '다 됐다' 판정 | `goals.json`, `scripts/goal_gap.py` | `tests/test_goal_gap.py` |
| 검수대(문항·검사·채점) | `bench/FROZEN` | `tests/test_bench_frozen.py`, `tests/test_pr_split.py` |
| 측정 기록 | `bench/ledger.jsonl` | `tests/test_ledger.py` |
| 병합 조건(필수 검사) | `scripts/merge_pr.py` | `tests/test_merge_pr.py`, CI의 `merged` 작업(main에 들어온 커밋을 다시 확인) |
| 되돌아보기 간격 | `scripts/retro_due.py` | `tests/test_retro_due.py`, CI의 `review` 작업 |
| 위 감시 장치들 자신 | `bench/GUARDS` | `tests/test_guards_frozen.py` |
| 사용자가 정한 것(일감 목록) | `decisions.json` | `tests/test_decisions.py`, 따로 리뷰(`scripts/review_packet.py`) |
| 따로 리뷰, 시도 3번 | `scripts/merge_pr.py` | `tests/test_merge_pr.py` |
| 따라 하기 화면 규격 | `addon/blender_tutor/hud_style.py`, `docs/design_system.md` | `tests/test_hud_style.py` |

## 스스로 하는 것

- 브랜치·커밋·푸시·PR은 묻지 않고 한다. 되돌릴 수 있는 일은 묻지 않고 먼저 하고 보여 준다. 스스로 걸어 둔 불필요한 제약은 푼다. (2)
- CI가 통과한 변경은 스스로 main에 병합한다. CI가 실패한 PR과 사용자가 보류한 PR은 병합하지 않는다. 보류한 PR에는 `hold` 딱지를 붙이고, 딱지가 붙으면 CI가 실패한다. (14)
- 병합은 `scripts/merge_pr.py`로만 한다. PR에 `merge` 딱지를 붙이면 CI가 이 스크립트를 돌려, 필수 검사가 모두 통과한 PR만 병합한다(gh가 로그인된 곳에서는 직접 돌려도 된다). 병합 단추나 병합 도구를 바로 쓰지 않는다. 스크립트가 거절하면 까닭을 고치고, 못 고치면 사용자에게 알린다. (14)
- 따로 리뷰(11-30 사용자): 스크립트는 맥락 없는 검토자가 지금 head를 승인한 PR만 병합한다. PR을 만든 스레드가 `python3 scripts/review_packet.py` 출력만 새 하위 에이전트(구독, medium)에게 주고, 그 마지막 줄(`independent-review: approve|changes <sha>`)을 PR 댓글로 단다. changes면 지적한 것만 고쳐 푸시하고 다시 받는다. 예전의 `/code-review low` 단계는 이것이 대신한다.
- 시도 3번(11-30 사용자): 리뷰받은 head가 changes를 받거나 필수 검사에서 떨어지면 실패한 시도 하나다. 3번이면 스크립트가 병합을 멈추고 merge 작업이 실패한다. 그 스레드는 사용자에게 묻고, 사용자가 더 하라고 하면 PR 댓글에 `attempts: reset`을 단다. 점수 목표의 시도는 `hourly_check.py`의 STUCK_TRIES가 센다.
- 일감 목록(11-30 사용자): 사용자가 정한 것은 그 말을 들은 스레드가 `decisions.json`에 상태와 함께 더한다(코디네이터는 스레드를 시작할 때 넘긴다). 줄은 지우거나 고쳐 쓰지 않고, 사용자가 접거나 바꾼 것만 dropped(note에 사용자 말)로 두고, 바꾼 것은 새 줄을 더한다. 사용자가 정한 게 아니라 AI 제안이었던 것은 proposal(note에 누구 제안인지)로 둔다. 만든 PR이 그 줄을 done으로 바꾸고, 검토자가 정말 만들었는지 본다.
- 되돌아보기: main에 병합이 정해진 횟수만큼 쌓이면 한다(`python3 scripts/retro_due.py`가 세고, 매시간 점검이 알린다. 밀려도 다른 PR을 막지는 않는다). 그동안 병합된 PR의 실패한 CI, 고쳐 올린 커밋, 충돌, 되돌린 것을 읽고, 두 번 나온 실수는 시험이나 CI 검사로 만든다. 기록은 `retros/<날짜>.md`에 남긴다. 그때 지난 설정 점검표(`/mnt/project-files/policy/audits/20261129_matt_pocock_15.md`)에서 "있음"이던 항목이 아직 그대로인지도 훑는다(목록 전체를 다시 돌리지는 않음).
- 결정은 스스로 내리고 CHANGELOG에 한 줄 남긴다.
- 하위 에이전트 노력치는 기본 medium, 큰 판단만 high까지 쓴다(xhigh·max는 쓰지 않음). 크고 어려운 판단은 Fable 일꾼에게도 맡긴다. (18)
- 막혔을 때: 설계가 갈리거나 확신이 없으면 웹에서 공식 문서와 남의 해법을 먼저 찾는다. 제안하기 전에 git 기록·CHANGELOG에서 그 주제를 찾아 본다. 같은 가정으로 고친 것이 두 번 떨어지면 그 가정부터 확인한다. (5)

## 묻는 것 (이것뿐) (2)

- 큰 돈: API 하루 상한을 넘는 실행(`bench.evaluate --over-cap`).
- 바깥 공개.
- 되돌릴 수 없는 삭제.

허락을 구하는 중간 질문은 만들지 않는다. 생각을 넓히는 되묻기는 1-2개까지 된다.

## 확인은 증거로, 실패는 가리지 않는다 (3·4)

- 자료는 끝까지 읽고 판단한다. 다른 스레드·하위 에이전트·바깥 AI의 말(특히 돈, 숫자, "다 됐다")은 파일이나 다시 돌릴 수 있는 명령의 출력으로 확인한다. 요약이나 "통과"라는 말은 증거가 아니다.
- 하위 에이전트에게 자료를 읽히면 보고 첫 줄에 읽은 범위와 마지막 항목을 쓰게 하고 실제 길이와 맞춰 본다.
- 실패를 성공처럼 숨기지 않는다. 처리할 수 없는 오류는 알린다.
- 실패를 봐야 하는 명령(push·병합·시험)은 출력을 `| tail`·`| head`로 자르지 않는다. 되돌리기 어려운 git 명령은 하나씩 돌리고 결과를 본다.

## 돈 (6·7)

- Anthropic API는 하루 상한까지만 쓴다. 값은 `bench/budget.py` 한 곳에 있고 여기에 숫자를 옮겨 적지 않는다. 넘기려면 사용자 허락(`--over-cap`)이 있어야 한다. 돈 드는 호출은 모두 `engine/spend.py`를 거쳐 지출 기록에 남는다.
- API는 제품 답 경로(`engine/`의 답·검색어·임베딩)에만 쓴다. 번역·채점·메뉴 그림 읽기·대리 답·분석은 모두 구독 일꾼이 하고, API로 돌리는 옵션은 없다(2026-11-30 사용자 "API 는 이거에만 쓰게끔"). `engine/spend.py` `product_caller`가 `engine/` 밖에서 온 유료 호출을 막는다(`tests/test_api_product_only.py`).
- Google·OpenAI API는 제품 검색용 임베딩에만 쓴다. 답·검토·채점에는 쓰지 않는다(`tests/test_spend_paths.py`).

## 측정 (9-13)

- 새50(점검 전용 50문항)과 봉인22(마지막에 한 번만 여는 22문항)는 어디로도 새지 않는다. 봉인22는 열지 않는다. 새50에서 꺼내도 되는 것은 맞은 수와, 문항을 못 보는 일꾼이 센 오답의 종류별 개수까지다. 고침은 개발 문항에서 같은 꼴을 찾아서만 한다. 이 문항들은 일꾼 보고, 바깥 AI 요청, 발표 시연에 넣지 않고, 세션 기록을 찾을 때 holdout·홀드아웃·봉인 낱말은 뺀다. (9)
- '다 됐다'와 목표 달성은 `python3 scripts/goal_gap.py` 출력으로만 판정한다. 목표 숫자는 `goals.json`에 있고 사용자만 바꾼다. 대리 측정(구독 일꾼이 API 대신 답해 보는 무료 측정) 숫자는 달성으로 치지 않는다. 제품 규칙은 Blender 사용 전체에 맞춰 만들고 개발 문항에 맞추지 않는다. 개발 문항에서만 오른 고침은 되돌린다. (10)
- 검수대·문항·측정 기록·감시 장치를 실패를 본 뒤에 느슨하게 고치지 않는다. 문항이나 채점 차례를 편의로 빼지 않는다. (11)
- 재는 쪽이 틀린 것으로 드러나면 고친다. 네 가지를 갖춘다. ① 틀렸다는 증거가 있다(Blender에서 직접 돌린 결과나 공식 설명서. "답이 떨어졌으니 검사가 틀렸겠지"는 증거가 아니다). ② 이유를 적어 다시 동결한다(`uv run python -m bench.freeze "이유"`, 감시 장치는 `--guards`). ③ 제품(`engine/`, `content/cards/`) 변경과 다른 PR로 낸다. ④ 견주던 쪽을 다시 잰다. 독립 검토는 기준이 느슨해졌다는 의심이 들 때만, 병합하는 스레드가 PR을 보고 정한다. (11)
- 숫자는 `uv run python -m bench.ledger` 출력으로 보고한다. 두 잣대(Blender 실행 + 엄격 채점)를 같이, 모든 판의 평균·범위와 판 수를 적고(대리는 2-3판, 실측이 한 판이면 "1판"), 가장 좋은 판만 고르지 않는다. 견줄 때는 같은 검수대 판, 같은 채점 모델(Opus)끼리만 견준다. (12)
- 구독 일꾼의 작업 폴더와 지시문에는 bench·eval·check·proxy 같은 낱말을 쓰지 않는다. (13)

## 새면 안 되는 것 (20·21)

- API 키, `.env`, 설명서 원문, 받은 자료는 커밋하지 않고 화면·로그에도 찍지 않는다(`tests/test_no_secrets.py`). 저장소는 언젠가 공개된다고 보고, 받은 자료는 처음부터 git이 무시하는 폴더에 둔다.
- 포럼·YouTube·StackExchange는 증상과 원인의 실마리로만 쓴다. 원문을 복사하거나 자막을 통째로 저장하지 않고, 자동 수집을 금지한 약관을 지킨다. 고침 글은 새로 쓰고 Blender 5.2에서 돌려 통한 것만 싣는다. 로고·상표는 쓰지 않고 답에는 근거 링크와 출처를 붙인다.

## Mac에서 일할 때 (24)

- 허락 창(컴퓨터 사용, 폴더 접근)을 띄우기 전에 코디네이터에게 먼저 알린다.
- Blender 화면 조작은 스크립트로 한다.
- 돈 드는 실행 전에 클라우드 지출 기록(`/mnt/project-files/v2/api_spend.jsonl`)을 Mac `data/api_spend_cloud.jsonl`로 옮기고, 실행 뒤 Mac `data/api_spend.jsonl`을 `/mnt/project-files/v2/api_spend_mac.jsonl`로 옮긴다. 하루 상한은 두 기록을 합해 읽고, Mac은 그날 옮긴 사본이 없으면 돈 드는 실행을 막는다(`engine/spend.py` `copies`, `bench/budget.py` `spent_today`).
- 확인이 끝나면 Blender를 닫고 "닫았다"고 적는다. 화면 잠금을 푼다. 시험 파일은 임시 폴더에 쓴다.
- Mac 폴더(`/Volumes/mac_ssd`)에서 지울 파일은 지우지 않고 `/Volumes/mac_ssd/proj/trash/<날짜>/`로 옮긴다. 클라우드 작업 공간은 사라지므로 상관없다.

## 발표까지만 (25) (만료 2026-12-03)

- 새 기능을 더하지 않는다. 답 품질 고침과 감시 장치는 계속한다.
- 시연 녹화 때는 커서를 빈 곳에 둔다.
- Mac의 옛 애드온 0.1.0은 꺼 둔 채로 두고 발표 뒤에 정한다.

만료일이 지나면 세션을 시작할 때 알림이 뜬다. 그때 이 절을 지우고 옛 애드온 정리를 사용자와 정한다.

## 다른 곳에 있는 규칙

| 규칙 | 기준 문서 |
|---|---|
| 답하는 태도와 말투(1), 시안을 보일 때(23) | 프로젝트 메모 `reply-style` |
| 구독 토큰(8), 멈추지 않는 고리(15) | `/mnt/project-files/policy/autonomy_loop.md` |
| 큰 단계 끝 5줄 점검(16) | `/mnt/project-files/policy/step_end_checklist.md` |
| 바깥 AI 부탁(17) | `/mnt/project-files/policy/external_ai_criteria.md` |
| 따라 하기 화면(22). 주황 강조색은 확정이고 다시 묻지 않는다 | `docs/design_system.md` |
| 제품 목표(질문당 비용, 첫 글자 속도) | `PLAN.md` 성공 기준, `goals.json` |
