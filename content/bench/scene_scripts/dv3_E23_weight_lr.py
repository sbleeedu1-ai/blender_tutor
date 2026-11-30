"""dev3 E23: a left/right symmetric block ("Body": a Cube cut 7 times so there is a vertex row on x=0, no Mirror
modifier) with vertex groups Arm.L and Arm.R. Arm.L already has a painted gradient on the +X side (x > 0.3);
Arm.R exists but is empty. Arm.L is the active group; the object is in Object Mode.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

for ob in list(bpy.data.objects):
    if ob.type == "MESH":
        bpy.data.objects.remove(ob)
bpy.ops.mesh.primitive_cube_add(size=2.0, location=(0, 0, 0))
body = bpy.context.active_object
body.name = "Body"
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.mesh.subdivide(number_cuts=7)
bpy.ops.mesh.select_all(action="DESELECT")
bpy.ops.object.mode_set(mode="OBJECT")
left = body.vertex_groups.new(name="Arm.L")
body.vertex_groups.new(name="Arm.R")
for v in body.data.vertices:
    if v.co.x > 0.3:
        left.add([v.index], min(1.0, (v.co.x - 0.2) / 0.8), "REPLACE")
body.vertex_groups.active_index = 0
bpy.ops.object.select_all(action="DESELECT")
body.select_set(True)
bpy.context.view_layer.objects.active = body
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv3_E23_weight_lr")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "body.blend"), copy=True)
