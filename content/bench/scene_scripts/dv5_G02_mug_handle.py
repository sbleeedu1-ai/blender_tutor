"""dev5 G02: a mug (cylinder) with a handle made as an open C-shaped strip of faces and a Solidify modifier
(Thickness 0.05). The handle was built in two halves; at the join the two halves have their own copies of the
vertices (not merged), and the lower half's faces point the other way (inward, red in Face Orientation). So
Solidify thickens the upper half inward and the lower half outward and leaves a step at the join (the 'pointy'
bottom the asker sees). The halves' outer rims line up exactly, so the handle looks whole before Solidify.
Objects "Mug" (cylinder r 1, height 2) and "Handle" (arc radius 0.5 around (1.4, 0, 0) in XZ, -90..90 degrees,
width 0.3 in Y, 12 segments per half). Object Mode, Handle selected and active.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import math
import os

import bmesh
import bpy
from mathutils import Vector

bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=1.0, depth=2.0, location=(0, 0, 0))
mug = bpy.context.object
mug.name = mug.data.name = "Mug"

CX, CZ, R, W, N = 1.4, 0.0, 0.5, 0.15, 12
bm = bmesh.new()


def half(a0, a1, flip):
    rows = []
    for i in range(N + 1):
        a = math.radians(a0 + (a1 - a0) * i / N)
        x, z = CX + R * math.cos(a), CZ + R * math.sin(a)
        rows.append((bm.verts.new((x, -W, z)), bm.verts.new((x, W, z))))
    for (a, b), (c, d) in zip(rows, rows[1:], strict=False):
        f = bm.faces.new((a, c, d, b))
        f.normal_update()
        # outward = away from the arc centre
        out = f.calc_center_median() - Vector((CX, 0, CZ))
        if (f.normal.dot(out) > 0) == flip:
            f.normal_flip()


half(0, 90, flip=False)   # upper half: normals outward
half(-90, 0, flip=True)   # lower half: normals inward (red)
me = bpy.data.meshes.new("Handle")
bm.to_mesh(me)
handle = bpy.data.objects.new("Handle", me)
bpy.context.collection.objects.link(handle)
for o in bpy.context.selected_objects:
    o.select_set(False)
bpy.context.view_layer.objects.active = handle
handle.select_set(True)
sol = handle.modifiers.new("Solidify", "SOLIDIFY")
sol.thickness = 0.05
print("handle verts", len(me.vertices), "faces", len(me.polygons))
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv5_G02_mug_handle")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
