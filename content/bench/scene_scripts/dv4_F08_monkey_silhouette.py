"""dv4 F08: Suzanne (monkey, 507 vertices) at the origin turned 30 degrees about Z, seen by the default camera
(7.36, -6.93, 4.96 looking at the origin). The 3D View looks through the camera (Numpad 0). The asker wants the
outline seen from this view as a flat (planar) mesh and keeps the monkey. Object Mode, "Suzanne" selected.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import math
import os

import bpy

bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.ops.mesh.primitive_monkey_add(location=(0, 0, 0), rotation=(0, 0, math.radians(30)))
ob = bpy.context.active_object
ob.name = "Suzanne"
for scr in bpy.data.screens:
    for area in scr.areas:
        if area.type == "VIEW_3D":
            area.spaces[0].region_3d.view_perspective = "CAMERA"
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv4_F08_monkey_silhouette")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
