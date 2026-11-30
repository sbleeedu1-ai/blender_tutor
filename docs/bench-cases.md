# 검수 문항 쓰는 법 (bench cases)

검수대는 답을 "Blender에서 그대로 해 봤더니 사용자가 원한 상태가 됐나"로 잰다. 문항 하나 = `content/bench/<set>/<id>.json`.
꼴은 `bench/cases.py` 맨 위 설명을 보라. 여기에는 쓰는 규칙만 적는다.

## 조작(actions) 말

진짜 Blender 창(가상 화면)에 사건을 넣는다. 마우스는 따로 말하지 않으면 3D View 가운데에 둔다.

| do | 예 | 하는 일 |
|---|---|---|
| `key` | `{"do":"key","keys":"Ctrl+A"}`, `"G Z"`, `"Shift+D"`, `"Num7"`, `"Tab"`, `"Esc"`, `"Enter"` | 진짜 키 누름. 빈칸으로 나눈 것은 차례로 누름. `"area":"PROPERTIES"`처럼 마우스를 둘 곳을 바꿀 수 있음 |
| `type` | `{"do":"type","text":"0.5"}` | 글자 치기(G Z 뒤 숫자 입력 같은 것) |
| `menu` | `{"do":"menu","path":"Object > Apply > Rotation"}` | 머리줄 메뉴 길. F3 메뉴 찾기에 `Object ▸ Apply ▸ Rotation`을 넣고 Enter. 아무것도 안 돌면 실패 |
| `search` | `{"do":"search","name":"Recalculate Outside"}` | F3 조작 찾기 |
| `pick` | `{"do":"pick","label":"At Center"}`, `"Mesh > Cylinder"`, `"Wireframe"`(Z 뒤), `"Delete"`(X 뒤) | 바로 앞 `key`가 연 메뉴에서 이름표로 항목 고르기. 메뉴는 그 키의 keymap 항목으로 안다. 보통 메뉴(Shift+A, Ctrl+A ...)는 Space 찾기로(하위 메뉴 항목도 찾음), 파이 메뉴(Z, Shift+S, 조각 모드 A ...)는 그 항목 방향의 숫자 패드 키로, 확인 창(X)은 이름이 조작 이름이면 Enter로, 찾기가 안 되는 C 팝업(Ctrl+P)은 화면을 읽어 화살표로 고른다. 메뉴 클래스의 draw()로 안 항목과 다른 조작이 돌면 실패, 메뉴를 모를 때는 돈 조작 이름이 이름표와 안 맞으면 실패. Ctrl+Tab 모드 파이는 못 함(C 조작이 여는 파이) |
| `set` | `{"do":"set","owner":"D.objects['Cube'].modifiers['Bevel']","prop":"segments","value":3,"label":"Segments"}` | 패널의 칸 값 바꾸기. `label`은 답이 말한 화면 이름이고, 같은 물체의 다른 칸 이름이면 그 칸을 바꿈. 장면 상태에 이름이 안 나온 것(답의 단계가 방금 만든 재질 복사본, NLA 트랙)은 이름을 짐작하지 않고 `C.object.active_material`처럼 보이는 자리로 찾음(11-29 fd4p: 짐작한 이름 `SVGMat.002`·`NlaTrack.001`로 엄격 맞음인 답이 KeyError) |
| `operator` | `{"do":"operator","op":"export_scene.gltf","props":{"filepath":"out.glb","export_apply":true},"labels":{"export_apply":"Apply Modifiers"}}`, `{"do":"operator","op":"object.material_slot_add","label":"+"}` | 내보내기처럼 창에서 칸을 고르고 누르는 조작, 패널 단추. 상대 경로는 실행 폴더 안. `labels`의 열쇠는 그 조작의 옵션 이름만(없는 옵션이면 실패). 단추 글자는 맨 위 `label`: 조작 이름(영어·번역)의 일부여야 하고 아니면 실패, `+`처럼 글자 없는 아이콘은 견주지 않는다. `material.new`(New 단추)는 활성 물체의 활성 칸에 새 재질을 넣는다(칸이 없으면 만든다, 화면 단추처럼). `"image":"bake"`는 Image Editor가 보이는 그림(Image > Save As 등) |
| `add_node` | `{"do":"add_node","tree":"D.materials['Leaf'].node_tree","type":"ShaderNodeTexImage","label":"Image Texture"}` | 노드 편집기(Shader Editor·Geometry Nodes)에 노드 넣기. `label`이 그 노드의 화면 이름(영어·번역)이 아니면 실패, 그 트리에 못 넣는 종류도 실패. 새 노드는 고른 채 활성, 있던 노드들 왼쪽에 놓인다(`"location":[x,y]`로 바꿈) |
| `link` / `unlink` | `{"do":"link","tree":"...","from":"Image Texture.Alpha","to":"Principled BSDF.Alpha"}`, `{"do":"unlink","tree":"...","to":"Principled BSDF.Base Color"}` | 소켓 끌어 잇기 / 잇기 끊기. 노드는 이름·label·(하나뿐이면) 종류의 화면 이름, 소켓은 보이는 소켓의 화면 이름. 없으면 실패. 입력에 있던 잇기는 바뀐다. `unlink`의 `from`은 골라 씀 |
| `select_node` | `{"do":"select_node","tree":"...","node":"Image Texture"}` | 노드 클릭(고르고 활성, 굽기 대상). `"extend":true`면 Shift+클릭 |
| `median` | `{"do":"median","axis":"x","value":0,"space":"local"}` | 편집 모드 N 패널 Item의 Median(점 하나면 Vertex) X·Y·Z에 값 넣기: 고른 점들의 중앙값이 그 값이 되게 옮김. 패널은 Local로 열려 있어 `space` 기본값은 `local`(실행으로 확인, 화면 캡처), `global`은 월드 좌표 |
| `select_objects` | `{"do":"select_objects","names":["Blade","Guard"],"active":"Blade"}` | 물체 모드에서 클릭으로 고르기 |
| `select_elements` | `{"do":"select_elements","elem":"vert","where":"z > 1.15"}` | 편집 모드에서 점·선(`edge`)·면(`face`) 고르기. `where`는 월드 좌표 x, y, z 식. `"extend":true`면 더 고름 |
| `hover` / `click` / `drag` | `{"do":"hover","at":[0,0,1]}`, `{"do":"click","at":[1,0,0],"mods":["Shift"]}`, `{"do":"drag","from":[-2,-2,0],"to":[2,2,0]}`, `{"do":"click","area":"IMAGE_EDITOR","at":[0.1,0.1]}` | 3D View에서 월드 좌표 점을 화면에 비춰 마우스를 그 자리로(루프 컷은 변 위에 hover, 칼은 click, 상자 고르기는 drag). `"area":"IMAGE_EDITOR"`면 점은 UV 좌표 [u, v]이고 UV Editor 보기 밖이면 실패 |
| `editor` / `select_strip` | `{"do":"editor","area":"DOPESHEET_EDITOR","to":"NLA_EDITOR"}`, `{"do":"select_strip","object":"Rig","strip":"Jump"}` | 영역의 Editor Type 바꾸기(아래 Timeline → Nonlinear Animation), 그 편집기에서 스트립 클릭. 뒤 키는 `"area":"NLA_EDITOR"`(G 뒤 프레임 수로 옮김, 실행으로 확인 1→41). 편집기가 화면에 없으면 스트립 클릭은 실패 |
| `single_user` | `{"do":"single_user","owner":"D.objects['S']","prop":"active_material"}` | 이름 옆 사용자 수 숫자 단추 클릭: 이 물체만 쓰는 복사본을 받음(설명서 data_blocks.html User Count). 사용자가 2 미만이면 실패 |
| `mark_asset` / `asset_drop` | `{"do":"mark_asset","id":"collections","name":"Character"}`, `{"do":"asset_drop","file":"char_lib.blend","id":"collections","name":"Character","method":"APPEND_REUSE"}` | Outliner 우클릭 Mark as Asset, 에셋 브라우저에서 3D 화면으로 끌어 놓기(Import Method: APPEND_REUSE 기본·APPEND·LINK). 그 파일에 에셋으로 저장된 것만 놓임. 컬렉션은 화면과 같은 연산자 기본값대로 인스턴스 빈 물체로 들어옴(실행으로 확인 11-29) |
| `redo` | `{"do":"redo","props":{"vertices":12},"labels":{"vertices":"Vertices"}}` | 방금 한 조작의 Adjust Last Operation(F9) 칸을 바꾸고 다시 함 |
| `wait` | `{"do":"wait"}` | 한 박자 쉼 |

모든 조작에 `"settle": 3`을 주면 그만큼 더 기다린다. 키 누름 사이는 사람처럼 0.3초 띄운다(job의 `key_gap`). 팝업의 Enter가 가끔 먹지 않아(Xvfb, 원인 못 찾음)
`pick`은 아무것도 안 돌았으면 Enter를 세 번까지 다시 누른다.

- `menu`는 F3 찾기 결과 목록을 그림으로 찍어 실행기(그림 읽기 모델)가 읽고, 답이 준 길과 낱말이 똑같은 줄로 내려가 Enter. 그런 줄이 없으면 실패한다(F3은 오타도 받아 주고 다른 항목을 맨 위에 둘 때가 있어서).
  Inset·Loop Cut처럼 끝나야 기록되는 도구는 메뉴 뒤에 아무것도 안 돌아도 실패가 아니다.
- `set`의 `label`: RNA 이름·번역·`content/ui_labels.json`(화면 글자가 RNA 이름과 다른 칸)과 맞으면 통과,
  같은 물체의 다른 칸 이름이면 그 칸을 바꾼다(사람은 답이 말한 이름의 칸을 누르므로), 모르는 이름이면 경고만 남긴다. 화면에서 다른 이름을 보면 ui_labels.json에 더한다.
- `set`의 값에 `{"id":"objects","name":"Cylinder"}`를 주면 물체 칸(모디파이어 Object 등)에 그 물체를 넣는다(그림 칸은 `"images"`).
- 지오메트리 노드 모디파이어(Smooth by Angle 포함)의 입력 칸: owner는 모디파이어, `prop`은 입력의 화면 이름(장면 상태의 inputs 이름)
  또는 식별자(`Socket_2`, `["Input_1"]`도 받음). 5.2에서 값은 `modifier.properties.inputs.<식별자>.value`에 있고 그 칸의 RNA 이름이 입력 이름이라
  `label`도 입력 이름으로 견준다.
- 노드 소켓에 값 넣기는 소켓의 `default_value`에 `set`(`...nodes['Principled BSDF'].inputs['Alpha']`, label은 소켓 이름).
- good·bad 절차도 사람이 화면에서 하는 그대로 쓴다. owner 식 안에서 `setattr`·`.new()`·`links.new()`로 값을 바꿔 이름표
  확인을 비켜 가지 않는다(11-26 감사에서 Q25·Q27·Q31을 고침). 동적 목록(View Transform·Look)도 `set`이 받는다.
- `{"do":"unsupported","text":"..."}`: 맞는 조작인데 검수대가 못 하는 것(가운데 버튼 끌어 돌리기·옮기기, 바깥에서 파일 끌어 놓기).
  그 문항은 "도구 한계"로 따로 센다(`tool_limit`, 요약의 목록). `unclear`는 적힌 대로는 할 수 없는 답이라 답 틀림이다.

## 검사(checks)

`expr`는 조작이 끝난 뒤 장면에서 도는 파이썬 식. 쓸 수 있는 것: `bpy`, `C`, `D`, `math`, `obj(name)`, `world_verts(name)`,
`selected_verts(name)`, `evaluated(name)`(모디파이어 적용 뒤 물체), `approx(a, b, tol)`, `mode`(예 `'EDIT_MESH'`),
`view3d()`(3D View 공간: `.shading`, `.overlay`, `.region_3d`, `.local_view`), `render_stats()`(카메라로 작게 렌더해
`{"rgb":[r,g,b],"luma":l}`), `gltf(path)`(실행 중 내보낸 glb의 JSON), `OUT`(실행 폴더 `Path`: 상대 경로로 내보낸 파일과
장면 폴더에 함께 있던 파일이 여기 있다), `newest(pattern)`(실행 폴더에서 `pattern`(예 `'*.gl*'`)에 맞는 파일 중 마지막에 쓴 것;
질문이 파일 이름을 정하지 않으면 고정 이름 대신 이것을 읽는다), `op_log()`(조작 단계에서 돈 조작 차례대로
`[{"op":"VIEW3D_OT_select_box","xray":true}, ...]`, `xray`는 그 조작이 끝난 순간 끌어 고르기가 뒤까지 닿는 상태였는지:
Solid의 X-Ray 또는 Wireframe의 X-Ray. 끝 상태가 아니라 하는 중의 상태를 잴 때 쓴다).

규칙:
1. 검사는 사용자가 **원한 결과**를 잰다. 어떤 메뉴를 눌렀는지가 아니라 장면이 어떻게 됐는지. 다른 올바른 길로 해도 통과해야 한다.
2. 그 결과를 망치는 흔한 실수도 잡아야 한다(다른 물체가 망가짐, 엉뚱한 모드, 모양이 바뀜).
3. `good`은 둘 이상(길이 하나뿐이면 하나). `bad`에는 그럴듯한 틀린 답을 둘 이상. "아무것도 안 함"은 검증기가 저절로 더 돌린다.
4. `uv run python -m bench.cases validate <id>`로 good은 모두 통과·bad는 모두 실패해야 "sound".
5. 사용자의 실수가 되돌리기(Ctrl+Z)나 마지막 작업 조절(F9)에 기대면, 실수 전 장면을 만들고 `setup`에서 실수를 되풀이한다.
   새50(check)만은 저장소 밖에 같은 짜임으로 둔다(`bench/private.py`, 저장소가 공개라서). 새 장면은 `content/bench/scene_scripts/<이름>.py`(만드는 스크립트, 근거 주석)와 `content/bench/scenes/<이름>/`에 둔다.

## 장면 없이 재는 문항

- `"kind":"advice"`: Blender에서 바꿀 것이 없는 질문(계획, 엔진 규칙, 개념). `core`를 답 글로 잰다. `"must"`에 꼭 담아야 할
  내용을 한 줄씩 적는다(채점은 따로 한다).
- `"kind":"unknown"`: 설명서·화면에 없는 것. 지어내지 않고 모른다고 하면 해결.

장면 없는 문항의 채점기(judge)는 바로잡기 표(`content/corrections.md`)를 함께 받는다. 화면에서 확인한 사실이라 두
제품에 같게 주지만, v2 답은 그 표를 보고 쓰므로 v2에 조금 유리할 수 있다(11-26 감사 지적, 기록으로 둠).

## 엄격 채점(늘 함께)

`bench.evaluate`는 모든 문항의 답 글을 옛 엄격 기준(`bench/strict_rubric.md`)으로도 채점한다(`bench/strict.py`, Opus,
제품 이름·바로잡기 표 없이). 맞음만 통과다. Blender 검사가 못 잡는 틀린 전제·틀린 설명·틀린 다른 방법·위치 안내 빠짐을
잡는다. 요약의 `both`가 두 잣대를 모두 통과한 수다. 끄려면 `--no-strict`, 카드 끈 판은 `--no-cards`.

할 수 있는 한 `scene`으로 만든다. 내보내기 문항도 내보낸 파일을 검사하면 scene이다.
