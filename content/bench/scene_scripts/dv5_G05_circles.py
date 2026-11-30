"""dev5 G05: three circle objects (Add > Mesh > Circle, 32 vertices, no fill) lying flat on the XY plane, each with
its own radius and place: Circle r 0.5 at (-3, 0, 0), Circle.001 r 1.0 at (0, 2, 0), Circle.002 r 0.3 at (3, -1, 0).
Each circle's origin is its centre and its scale is 1. The default Cube is removed. Object Mode, nothing selected.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

bpy.data.objects.remove(bpy.data.objects["Cube"])
for r, loc in ((0.5, (-3, 0, 0)), (1.0, (0, 2, 0)), (0.3, (3, -1, 0))):
    bpy.ops.mesh.primitive_circle_add(vertices=32, radius=r, location=loc)
    print(bpy.context.object.name, r, loc)
bpy.ops.object.select_all(action="DESELECT")
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv5_G05_circles")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
