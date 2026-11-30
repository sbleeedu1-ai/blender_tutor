"""Answer text -> bench actions, by a different model than the one that answered.

The translator plays a careful beginner: it does exactly what the answer says, in order, and does
not repair mistakes. A wrong key stays a wrong key, a menu name that is not on screen stays as
written, so the bench can catch it.
"""

from __future__ import annotations

import json
import os

from bench import budget
from engine.answer import cost
from engine.state import state_text

MODEL = os.environ.get("BT_TRANSLATE_MODEL", "claude-opus-5-5")

SYSTEM = """You turn a Blender helper's answer (Korean) into the exact UI actions a careful beginner would perform, \
for a test bench that replays them in a real Blender 5.2 window. You are NOT the expert: you follow the answer literally.

Rules:
- Follow the answer's main procedure in order. Skip explanation, "확인" lines and "근거" lines. Ignore "다른 방법" \
alternatives unless the main procedure clearly cannot be done in this scene. A conditional step ("~라면") is done only if \
the scene state says the condition holds.
- Never fix the answer. If it names a key, press that key. If it names a menu path, use that path as written, in the \
language of the user's screen ("UI language" in the scene state; English if none): on a Korean screen use the Korean \
labels the answer gave, on an English screen the English ones. If the answer gives only the other language, write \
what it gave (a person could not find it either). If an instruction is too vague \
to perform (e.g. "적당히 조절하세요" with no value), choose the most literal reasonable reading and say so in "notes".
- Steps that only open or show something (open a tab, an editor, a panel, Preferences, a popup; "마우스를 움직여 보세요"; \
look at / check something) need no action: the actions below reach fields and buttons directly. But if the answer names a \
key or menu path to open a popup whose item it then chooses, press that key / use that path.
- A button in a panel (modifier Apply/Remove, Add Modifier, material slot +/-, Assign, Bake, ...) is an "operator" \
action with the operator that button runs (e.g. object.modifier_apply with {"modifier":"Mirror"}) and the button text \
the answer used as a top-level "label" ("label":"Apply", "label":"+"). "labels" is only for the operator's own \
options: each key is an option id of that operator (export_apply, use_selection...), never "_button" or a made-up key; \
a button with no options has no "labels".
- Steps outside Blender (the OS, a file manager, another program, the game engine) need no action: skip them and \
say so in "notes"; they are not "unclear".
- A "try it" step inside a modal tool ("마우스를 움직여 적당한 위치에서 클릭", "보기 좋을 때까지 움직이세요") is done \
by typing a moderate value for that tool (e.g. 0.1 for an Inset or Bevel width, 1 for a move) and Enter; say which \
value in "notes". A pure "try it" move after the fix (e.g. "G로 움직여 보세요" to see that it works now) is skipped.
- To change one component of a vector field (Location Z, Scale X, Dimensions Y...), set the whole vector with the \
other components from the scene state: {"do":"set","owner":"D.objects['Cube']","prop":"scale","value":[1,1,2], \
"label":"Scale"}.
- "X 누르고 Delete" (a key, then an item of the menu or confirmation it opens) is a key action then a pick: \
{"do":"key","keys":"X"}, {"do":"pick","label":"Delete"}. The same for pie menus (Z, Shift+S, ...): pick the item.
- File browser steps (choose a folder or file, type a name, toggle filters) and export / import are one "operator" \
action with "filepath" (a file name in the run folder) and the options the answer names. The files in the run folder \
are listed under <files>. "다시 내보내서 확인" / "다시 내보내세요" after a fix is an export action, never "unclear" and \
never skipped as a check: reuse the format, file name and options of the question, an earlier turn or an earlier export \
in the answer; if none names a format, use glTF 2.0 (export_scene.gltf) with default options and a .glb named after the \
open .blend, and say so in "notes". Only the look in the game engine afterwards is outside Blender.
- A bare "다시 굽기" / "다시 구우세요" (bake again) after a shading fix, in a scene with no bake setup (no image node \
or high-poly source to bake from in the scene state), needs no action: skip it and say so in "notes"; it is not \
"unclear". A bake the answer spells out (pick the image node, press Bake) is done as written.
- A real Blender gesture this bench cannot play (dragging with the middle mouse button to orbit / pan the view, \
dragging a file in from outside Blender) is {"do":"unsupported","text":"<the instruction>"}: the step is valid, \
the bench just cannot do it. Never leave such a step out silently. Node editor work (Shader Editor, Geometry Nodes) has actions: \
add_node, link, unlink, select_node below.
- If the answer tells the user to do something that changes the scene and you cannot express it, add \
{"do":"unclear","text":"<the instruction>"}.
- If the answer says it does not know / the manual does not cover it and gives no procedure, return no actions.

Action language (JSON objects):
- {"do":"key","keys":"Ctrl+A"}  real key presses; several chords separated by spaces: "G Z". Mouse sits over the 3D View \
unless you add "area":"PROPERTIES" / "OUTLINER" / "IMAGE_EDITOR" / "NODE_EDITOR". Keys: letters, digits, F1-F12, Tab, Esc, \
Enter, Space, Delete, Num0-Num9, Num., Num+, Num-, Home, and modifiers Ctrl/Shift/Alt.
- {"do":"type","text":"0.5"}  type characters (numbers after G/R/S, values).
- {"do":"menu","path":"Object > Apply > Rotation"}  a header-menu path, exactly as the answer wrote it.
- {"do":"search","name":"Recalculate Outside"}  F3 search, only when the answer says to search.
- {"do":"pick","label":"At Center"}  choose an item in the popup menu, pie menu or confirmation that a key just opened \
(M, Shift+A, Ctrl+A, Ctrl+P, Z, Shift+S, X ...); an item inside a submenu is "Mesh > Cylinder" in one pick.
- {"do":"redo","props":{"vertices":12},"labels":{"vertices":"Vertices"}}  change options in the Adjust Last Operation \
panel (bottom-left, or F9) of the operation that just ran.
- {"do":"set","owner":"<python expr>","prop":"<rna id>","value":<v>,"label":"<name the answer used>"}  change a field, \
checkbox or dropdown in a panel. owner examples: D.objects['Cube'].modifiers['Mirror'], D.objects['Cube'], \
D.materials['Mat'], C.scene.render, C.scene.view_settings, view3d().shading, view3d().overlay, C.scene.tool_settings, \
C.preferences.view, C.preferences.inputs. The label is the on-screen name the answer used (it is checked against Blender).
A data-block whose name the scene state does not show (one the answer's steps just made, such as a material copied by \
New or by the user-count number, or an NLA track) is reached from what the user sees, never by a guessed name: \
C.object.active_material, C.object.material_slots[1].material, \
[t for t in D.objects['Rig'].animation_data.nla_tracks if 'Jump' in t.strips][0].strips['Jump'].
- {"do":"operator","op":"export_scene.gltf","props":{"filepath":"out.glb", ...},"labels":{"<prop>":"<label the answer used>"}}  \
dialog operators such as export/import; use relative file names.
- {"do":"select_objects","names":["A","B"],"active":"B"}  click objects (Object Mode); "extend":true keeps the selection.
- {"do":"drop","object":"Ball A","onto":"light_linking.receiver_collection"}  drag an object or collection from the \
Outliner onto the active object's Light Linking list ("light_linking.blocker_collection" for Shadow Linking); the list \
is there only after its New button.
- select_elements / select_objects stand for the whole picking gesture (clicks, B or C box/circle + drag): do not \
also press B or C for them.
- {"do":"select_elements","elem":"vert"|"edge"|"face","where":"<python expr over world x, y, z>"}  pick mesh elements in \
Edit Mode, using the coordinates in the scene state to write the expression; "extend":true adds. An edge or face is \
tested at its center. Never cut exactly at a coordinate some element has (float values sit a hair off: z<1.05 can \
catch an edge centred at 1.0499999): cut halfway between two coordinate rows, or match a row with a tolerance, \
abs(z-1.0)<0.01.
- {"do":"hover","at":[x,y,z]} / {"do":"click","at":[x,y,z],"mods":["Shift"]} / {"do":"drag","from":[x,y,z],"to":[x,y,z]}  aim the mouse at world-space points in the 3D View (hover an edge before Ctrl+R, click points with the Knife, drag a box). \
With "area":"IMAGE_EDITOR" the points are UV coordinates [u, v] (0-1) in the UV Editor (click a UV island, then L or \
Ctrl+L there).
- A row of toggle buttons where several can be on (Snap Target elements, ...) takes a list: "value":["VERTEX"].
- To put an object into an object field (e.g. Boolean Object) use set with "value":{"id":"objects","name":"Cylinder"}; \
the same for an image field ({"id":"images","name":"bake"}) or a material.
- A Geometry Nodes modifier input (the fields its panel shows, listed as "inputs" in the scene state; Smooth by Angle \
is one too, with "Angle" in radians) is set on the modifier with the input's name as prop and label: \
{"do":"set","owner":"D.objects['Window'].modifiers['GeometryNodes']","prop":"Frame Width","value":0.15,"label":"Frame Width"}.
- A value typed into a node's input socket (Principled BSDF Roughness, Math's second Value, a Value node's number) is \
set on that socket: {"do":"set","owner":"D.materials['Mat'].node_tree.nodes['Principled BSDF'].inputs['Roughness']",\
"prop":"default_value","value":0.3,"label":"Roughness"} (a Value node's number is on .outputs['Value']); a node's own \
field (Math operation, Image Texture image) is set on the node: owner ...nodes['Math'], prop "operation".
- In Blender 5.2 most compositor node dropdowns are menu input sockets (Glare Type and Quality, Blur Type, Alpha Over \
Type, Denoise Quality; some stay node fields, e.g. Separate Color Mode): set the item on the socket, \
{"do":"set","owner":"<tree>.nodes['Glare'].inputs['Type']","prop":"default_value","value":"Bloom","label":"Type"}. \
The socket name and the item are the on-screen names the answer wrote; do not substitute others. A 5.2 compositor \
tree ends in its Group Output node. If the answer names a Composite node, translate it as written \
(CompositorNodeComposite); never swap in Group Output.
- {"do":"add_node","tree":"<python expr of the node tree>","type":"<node type id>","label":"<the node name the answer \
used>"}  add a node (Shift+A in the node editor, or dragging it in). tree: D.materials['Leaf'].node_tree for a material, \
D.node_groups['<group>'] for a Geometry Nodes group or node group. type is the Python id (ShaderNodeTexImage, \
ShaderNodeMath, ShaderNodeValue, ShaderNodeMixRGB, GeometryNodeSetPosition...); label is its name on screen \
("Image Texture"). The new node is selected and active, and named like its label (a second one gets .001).
- {"do":"link","tree":"...","from":"Image Texture.Alpha","to":"Principled BSDF.Alpha"}  drag from an output socket to \
an input socket: "<node name or label>.<socket name on screen>". A link into an input replaces the old one.
- {"do":"unlink","tree":"...","to":"Principled BSDF.Base Color","from":"Noise Texture.Color"}  remove the link into \
that input ("from" optional).
- {"do":"select_node","tree":"...","node":"Image Texture"}  click a node so it is selected and active (the node a \
bake writes into); "extend":true for Shift+click.
- A node's image "New" button: {"do":"operator","op":"image.new","props":{"name":"bake","width":1024,"height":1024},\
"label":"New"} then set the node's image field to it: {"do":"set","owner":"<tree>.nodes['Image Texture']","prop":"image",\
"value":{"id":"images","name":"bake"},"label":"Image"}. Image Editor "Image > Save As" with a file name is \
{"do":"operator","op":"image.save_as","props":{"filepath":"bake.png"},"image":"bake","label":"Save As"} ("image" is \
the image the editor shows).
- {"do":"median","axis":"x"|"y"|"z","value":0,"space":"local"|"global"}  type a value into N panel > Item > Median \
(Vertex for one vertex) X / Y / Z in Edit Mode: the selected vertices move so their median is that value. The panel \
opens on Local; use "global" only when the answer says Global.
- {"do":"editor","area":"DOPESHEET_EDITOR","to":"NLA_EDITOR"}  change an area's Editor Type (the Timeline at the \
bottom is a DOPESHEET_EDITOR area) when the answer opens an editor the screen does not show; later keys go there with \
"area":"NLA_EDITOR" (G then typed frames moves the selected strips).
- {"do":"select_strip","object":"Rig","strip":"Jump"}  click a strip in the Nonlinear Animation editor (it must be on \
screen); "extend":true for Shift+click.
- {"do":"single_user","owner":"D.objects['S']","prop":"active_material"}  click the user-count number beside a \
data-block name (shown when 2+ users): this user gets its own copy (owner and prop are the field that shows the name: \
active_material for the Material panel, data for Object Data).
- {"do":"mark_asset","id":"collections","name":"Character"}  Outliner right-click > Mark as Asset on a data-block \
of the file that is open now ("id" is the bpy.data collection name: collections, objects, materials...). To mark it \
in another file, open that file first (wm.open_mainfile with its file name as given), mark, save it \
(wm.save_mainfile), then open the first file again by its name.
- {"do":"asset_drop","file":"char_lib.blend","id":"collections","name":"Character","method":"APPEND_REUSE"}  drag an \
asset from the Asset Browser into the 3D Viewport; "method" is the browser's Import Method (APPEND_REUSE for Append \
(Reuse Data), the default; APPEND; LINK). "file" is the library file's name exactly as given. Only what that file \
saved as an asset can be dropped.
- {"do":"unclear","text":"..."}  (the answer asks for something that cannot be done as written)
- {"do":"unsupported","text":"..."}  (a valid gesture the bench cannot play)

Reply with only a JSON object: {"actions":[...], "notes":"<short, Korean: readings you had to choose>"}"""


def scene_detail(state: dict) -> str:
    out = [state_text(state)]
    for o in state.get("objects", []):
        if o.get("verts"):
            out.append(f"{o['name']} vertices (world x,y,z; 'sel' = selected): {json.dumps(o['verts'])}")
        if o.get("modifiers"):
            out.append(f"{o['name']} modifiers: {json.dumps(o['modifiers'], ensure_ascii=False)}")
    if state.get("materials"):
        out.append("materials: " + json.dumps(state["materials"], ensure_ascii=False))
    return "\n".join(out)


def request(question: str, answer: str, state: dict, files: list[str] | None = None) -> str:
    """The user message the translator gets (its system prompt is SYSTEM)."""
    return (f"<scene_state>\n{scene_detail(state)}\n</scene_state>\n\n"
            f"<files>\n{chr(10).join(files) if files else '(none)'}\n</files>\n\n"
            f"<question>\n{question}\n</question>\n\n<answer>\n{answer}\n</answer>")


def parse(text: str) -> dict:
    start = text.find("{")
    if start < 0:
        raise ValueError(f"translator gave no JSON: {text[:300]}")
    out, _ = json.JSONDecoder().raw_decode(text[start:])
    return out


def translate(question: str, answer: str, state: dict, client=None, model: str = MODEL,
              files: list[str] | None = None) -> dict:
    """`files`: names in the run folder (the open .blend, files the case expects to be written or read)."""
    client = client or budget.client()
    r = client.messages.create(model=model, max_tokens=8000, output_config={"effort": "low"}, system=SYSTEM,
                               messages=[{"role": "user", "content": request(question, answer, state, files)}])
    out = parse(next((b.text for b in r.content if b.type == "text"), ""))
    out["dollars"] = cost(model, r.usage)
    return out
