"""dev5 G16: a flat panel ("Panel", a plane cut once each way: 4 quads, 9 vertices) whose UV island fills
(0.1, 0.1)-(0.9, 0.9) in the UV Editor. The learner, used to 3ds Max's UV transform box, wants to scale the island
from one chosen UV vertex (the top-right corner at 0.9, 0.9) instead of the island centre. The file opens with the big
area of the Layout screen as a UV Editor (a small 3D View below), in Edit Mode with everything selected (UV Sync Selection is on, the 5.2 default here) and the
2D cursor at the centre (0.5, 0.5).
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv5_G16_uv_anchor")
os.makedirs(out, exist_ok=True)
bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.ops.mesh.primitive_plane_add(size=2.0, location=(0, 0, 0))
panel = bpy.context.active_object
panel.name = "Panel"
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.mesh.subdivide(number_cuts=1)
bpy.ops.object.mode_set(mode="OBJECT")
uv = panel.data.uv_layers.active
for loop in panel.data.loops:
    co = panel.data.vertices[loop.vertex_index].co
    uv.data[loop.index].uv = (0.5 + 0.4 * co.x, 0.5 + 0.4 * co.y)  # x, y in -1..1 -> 0.1..0.9
# The big 3D View of the Layout screen becomes a UV Editor (as the learner opens one there); the Timeline at the
# bottom becomes a 3D View. Switching workspace from a background script does not stick, so the areas change.
layout = bpy.data.screens["Layout"]
view3d = next(a for a in layout.areas if a.type == "VIEW_3D")
timeline = next(a for a in layout.areas if a.type == "DOPESHEET_EDITOR")
view3d.ui_type = "UV"
timeline.ui_type = "VIEW_3D"
uv_area = next(a for a in layout.areas if a.type == "IMAGE_EDITOR")
uv_area.spaces[0].cursor_location = (0.5, 0.5)
print("areas", [a.type for a in layout.areas], "pivot", uv_area.spaces[0].pivot_point)
bpy.context.view_layer.objects.active = panel
panel.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "panel.blend"), copy=True)
