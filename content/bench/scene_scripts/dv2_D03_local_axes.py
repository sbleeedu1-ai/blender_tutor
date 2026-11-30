"""D03 scene, one step before the asker's mistake: the default cube rotated 30 degrees on Z in Object Mode
(rotation not applied yet), Transform Orientation in the 3D View header already set to Local. The case's
setup replays the mistake: Ctrl+A > All Transforms, which bakes the rotation into the mesh so the object's
local axes become the world axes (the gizmo then shows world directions under Local).
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import math
import os

import bpy

ob = bpy.data.objects["Cube"]
bpy.context.view_layer.objects.active = ob
ob.select_set(True)
ob.rotation_euler = (0.0, 0.0, math.radians(30))
bpy.context.scene.transform_orientation_slots[0].type = "LOCAL"

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv2_D03_local_axes")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "cube.blend"), copy=True)
