"""grip_new one step earlier: the grip Cylinder is not added yet (blade Cube and guard Cube.001 only, guard
selected as after shaping it). The bench replays Shift+A > Cylinder (and for grip_scaled also S) in `setup`, so
the Adjust Last Operation panel / F9 and Ctrl+Z have the same history as for the user.
grip_new's Cylinder is a default one (32 sides, radius 1, depth 2) at the 3D cursor (origin), so Shift+A rebuilds it.
Run: blender -b content/bench/scenes/grip_new/검.blend --python this.py"""
import os

import bpy

bpy.data.objects.remove(bpy.data.objects["Cylinder"])
for ob in bpy.context.view_layer.objects:
    ob.select_set(ob.name == "Cube.001")
bpy.context.view_layer.objects.active = bpy.data.objects["Cube.001"]
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "grip_before_add")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "검.blend"), copy=True)
