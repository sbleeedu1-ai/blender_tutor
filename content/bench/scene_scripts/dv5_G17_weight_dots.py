"""dev5 G17: a left/right symmetric block ("Body": a Cube cut 5 times so there is a vertex row on x=0, no Mirror
modifier) with three vertex groups painted as a finished weight job: "Spine" over the whole body (1 - 0.8|x|),
"Arm.L" on the +X side and "Arm.R" on the -X side (0 at |x| 0.2 rising to 1 at |x| 1). The +X side is right; on the
-X side every third vertex lost its weight in Spine and Arm.R (removed from the group), which shows as polka dots
in Weight Paint. Spine is the active group; Object Mode.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv5_G17_weight_dots")
os.makedirs(out, exist_ok=True)
bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.ops.mesh.primitive_cube_add(size=2.0, location=(0, 0, 0))
body = bpy.context.active_object
body.name = "Body"
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.mesh.subdivide(number_cuts=5)
bpy.ops.mesh.select_all(action="DESELECT")
bpy.ops.object.mode_set(mode="OBJECT")
spine = body.vertex_groups.new(name="Spine")
arm_l = body.vertex_groups.new(name="Arm.L")
arm_r = body.vertex_groups.new(name="Arm.R")
broken = 0
for v in body.data.vertices:
    x = v.co.x
    side = arm_l if x > 0 else arm_r
    damaged = x < -0.01 and v.index % 3 == 0
    if damaged:
        broken += 1
    else:
        spine.add([v.index], 1.0 - 0.8 * abs(x), "REPLACE")
        if abs(x) > 0.2:
            side.add([v.index], min(1.0, (abs(x) - 0.2) / 0.8), "REPLACE")
body.vertex_groups.active_index = spine.index
print("verts", len(body.data.vertices), "broken", broken)
bpy.ops.object.select_all(action="DESELECT")
body.select_set(True)
bpy.context.view_layer.objects.active = body
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "body.blend"), copy=True)
