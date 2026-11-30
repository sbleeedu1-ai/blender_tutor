# 바로잡기 표 (Blender 5.2 화면 기준, 설명서·옛 지식과 다른 점)

화면에서 확인한 사실이다. 설명서 조각이나 옛 지식과 어긋나면 이 표를 따른다.

- Auto Smooth(Object Data > Normals)는 4.1에서 없어졌다. 5.2에서는 Object > Shade Auto Smooth(= Smooth by Angle 모디파이어)를 쓴다.
- EEVEE 머티리얼의 Blend Mode는 4.2부터 없다. Material Properties > Settings의 Render Method(Dithered/Blended)를 쓴다.
- Ctrl+Z로 되돌린 뒤에는 Adjust Last Operation 패널(F9)이 열리지 않는다. 방금 만든 것의 설정을 바꾸려면 F9 패널은 되돌리기 전에 쓰거나, 지우고 다시 만든다.
- Edit Mode의 Subdivide는 머리줄 `Edge > Subdivide`(또는 우클릭 메뉴)에 있다. `Mesh` 메뉴에는 없다.
- Shade Flat 상태의 메시에 Smooth by Angle 모디파이어만 더하면 그대로 각져 보인다. `Object > Shade Auto Smooth`를 쓴다(5.2 메뉴에 "Shade Smooth by Angle"이라는 항목은 없다).
- 노드 에디터에서 두 노드를 잇는 Make Links 단축키는 `J`다(F가 아님).
- 이미지 파일을 3D 화면에 끌어 놓으면 이미지 Empty가 생긴다(재질 텍스처가 되지 않는다).
- 모디파이어 설정을 다른 물체에 옮기려면 옮길 물체들을 고르고 마지막에 원본을 고른 뒤 `Ctrl + L` > Copy Modifiers, 또는 모디파이어 머리의 아래 화살표 > Copy to Selected.
- `S` `X` `0`은 피벗(기본 Median Point)을 기준으로 X 크기를 0으로 만든다. 점들을 X=0 위에 두려면 피벗을 3D Cursor로 하고 커서를 원점에 두거나, N 패널 Item의 Vertex X에 0을 넣는다.
- 5.2의 Add Modifier > Generate > Array는 노드로 된 새 Array다. Offset Method(Relative / Offset / Endpoint) 단추와 Offset·Translation 칸을 쓴다. 옛 Relative Offset·Constant Offset 칸은 "Array (Legacy)"에만 있다.
- FBX 내보내기 Transform의 Scale 기본값은 1.0이다(설명서는 10). Apply Transform은 실험 기능이라 뼈·애니메이션이 있으면 깨질 수 있다.
- `Edit > Undo History`는 단계 목록이 펼쳐지는 하위 메뉴라 F3 메뉴 찾기로는 안 나온다. 머리줄 Edit 메뉴를 직접 연다.
- 5.x 합성(Compositor)에는 Composite 노드가 없다. 합성 트리는 노드 그룹이고(장면의 Compositing Node Group), 끝은 `Group Output` 노드다. 렌더 결과는 Render Layers → (효과 노드) → Group Output의 Image로 잇는다. Glare Type 같은 합성 노드의 고르기 칸은 노드 위 입력 칸(드롭다운)이다.
- Edit Mode 머리줄 `Edge` 메뉴에는 `Mark Seam`과 `Clear Seam`이 바로 있다("Mark/Clear Seam" 같은 하위 메뉴는 없다).
