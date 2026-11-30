"""dev5 G01: a drawer front (box 1.6 x 0.3 x 0.6, scale applied) with a Bevel modifier (Amount 0.03, Segments 3,
Miter Outer Arc as the asker set it) and Object > Shade Smooth. With smooth shading and no sharp edges, the corner
normals of the big flat faces are averaged with the rounded bevel faces, so the flat faces get dark gradients and
faint diagonal streaks running from the corners (the 'squashed corner' look).
Object "Drawer", Object Mode, selected and active.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

cube = bpy.data.objects["Cube"]
cube.name = cube.data.name = "Drawer"
for v in cube.data.vertices:
    v.co.x *= 0.8
    v.co.y *= 0.15
    v.co.z *= 0.3
bpy.context.view_layer.objects.active = cube
cube.select_set(True)
bev = cube.modifiers.new("Bevel", "BEVEL")
bev.width = 0.03
bev.segments = 3
bev.miter_outer = "MITER_ARC"
bpy.ops.object.shade_smooth()
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv5_G01_drawer_bevel")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
