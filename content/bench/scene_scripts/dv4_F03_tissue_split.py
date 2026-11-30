"""dv4 F03: a tissue-like sheet (grid 9x9 vertices, 2 x 2 m, gently waved, Shade Smooth) where a 3x3 block of faces was
split off by a stray shortcut (Mesh > Split > Selection, Y), so its border vertices are doubled at the same places
and the sheet is in two loose pieces that still sit together (a visible seam). Object Mode. Mesh "Tissue".
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import math
import os

import bpy

bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.ops.mesh.primitive_grid_add(x_subdivisions=8, y_subdivisions=8, size=2.0, location=(0, 0, 0))
ob = bpy.context.active_object
ob.name = ob.data.name = "Tissue"
for v in ob.data.vertices:
    v.co.z = 0.15 * math.sin(2.2 * v.co.x) * math.cos(1.7 * v.co.y) + 0.1 * v.co.x * v.co.x
bpy.ops.object.shade_smooth()
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_mode(type="FACE")
bpy.ops.mesh.select_all(action="DESELECT")
bpy.ops.object.mode_set(mode="OBJECT")
for p in ob.data.polygons:
    c = p.center
    p.select = -0.5 < c.x < 0.25 and -0.25 < c.y < 0.5
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.split()
bpy.ops.mesh.select_all(action="DESELECT")
bpy.ops.mesh.select_mode(type="VERT")
bpy.ops.object.mode_set(mode="OBJECT")
print("verts", len(ob.data.vertices), "faces", len(ob.data.polygons))
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv4_F03_tissue_split")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
