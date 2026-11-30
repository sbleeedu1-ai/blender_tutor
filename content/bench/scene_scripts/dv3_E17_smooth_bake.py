"""dev3 E17: a low-poly pad (16-sided cylinder, top face inset and pushed 0.25 inward so the rim has a concave
90-degree step) that has been shaded smooth. The asker baked a normal map from a high-poly onto it and sees dark
smudges along the inner step (flat shading has no smudges, but they want smooth sides).
Pad: 16 sides (neighbouring side faces 22.5 degrees apart: fine smooth), cap/inner wall/floor edges 90 degrees apart
(these must not be smooth). Shade Smooth is on everywhere, no modifiers.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv3_E17_smooth_bake")
os.makedirs(out, exist_ok=True)
bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.8, depth=1.0, location=(0, 0, 0.5))
pad = bpy.context.active_object
pad.name = "Pad"
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_mode(type="FACE")
bpy.ops.mesh.select_all(action="DESELECT")
bpy.ops.object.mode_set(mode="OBJECT")
for p in pad.data.polygons:
    p.select = p.normal.z > 0.99
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.inset(thickness=0.2)
bpy.ops.transform.translate(value=(0, 0, -0.25))
bpy.ops.mesh.select_all(action="DESELECT")
bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.object.shade_smooth()
print("faces", len(pad.data.polygons))
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
