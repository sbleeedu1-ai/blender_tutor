# 답 카드 (answer cards)

처음 쓰는 사람이 자주 막히는 일반 상황 하나 = 카드 하나 = `content/cards/<slug>.json`.
답 엔진은 질문과 가까운 카드 1-2장을 설명서 조각보다 먼저 답 모델에게 준다. 카드는 Blender 5.2 화면에서 검수대로 확인한 것만 둔다.

```json
{
  "id": "origin-off-center",
  "situation": ["회전시키면 물체가 엉뚱한 점을 중심으로 돌아요", "원점(주황 점)이 물체 밖에 있어요"],
  "search": "set origin to geometry pivot rotate around wrong point",
  "cause": "물체의 원점(Origin)이 모양 가운데가 아닌 곳에 있다. 회전·크기는 원점을 기준으로 한다.",
  "steps": ["물체 모드에서 물체를 고른다", "`Object > Set Origin > Origin to Geometry` (오브젝트 > 원점을 설정 > 지오메트리에 원점)"],
  "check": "주황 점이 모양 가운데로 옮겨진다",
  "not": "원점만 옮기려면 Edit Mode에서 점을 옮기지 않는다(모양이 바뀐다)",
  "refs": ["https://docs.blender.org/manual/en/5.2/scene_layout/object/origin.html"],
  "bench": {"scene": "base", "setup": [], "actions": [], "checks": [{"name": "...", "expr": "..."}]}
}
```

- `situation`: 사용자가 말할 법한 한국어 문장 2-4개. `search`: 영어 검색어(설명서 낱말).
- `steps`: 정확한 키·메뉴·칸 이름. 영어 화면 이름과 괄호에 한국어 화면 이름(`data/menu_names/menu_names.json` 또는 `data/ui_ko_5.2/ko.po`에 있는 그대로, 지어내지 않음).
- `bench`: 그 상황을 만든 장면(+setup)에서 `steps`를 검수대 조작(docs/bench-cases.md)으로 옮긴 `actions`가 `checks`를 통과하고, 아무것도 안 하면 실패해야 한다. `uv run python -m bench.cards validate <id>`.
