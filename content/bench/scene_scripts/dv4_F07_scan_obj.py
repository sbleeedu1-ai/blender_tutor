"""dv4 F07: a 3D-scan-like lumpy part written as an OBJ whose numbers are millimetres (150 x 80 x 40), then imported
with File > Import > Wavefront (.obj) at the default settings (Scale 1, Forward -Z, Up Y). OBJ has no units, so the
object shows Dimensions 150 m x 80 m x 40 m in a scene with the default metric units. Object Mode, "scan" selected.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import math
import os
import tempfile

import bpy

bpy.data.objects.remove(bpy.data.objects["Cube"])
# The scanned part: an ico sphere with bumps, stretched to 150 x 80 x 40 (file units = mm).
bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=4, radius=1.0)
part = bpy.context.active_object
for v in part.data.vertices:
    v.co *= 1.0 + 0.04 * math.sin(7 * v.co.x) * math.cos(5 * v.co.y)
xs, ys, zs = ([v.co[i] for v in part.data.vertices] for i in range(3))
for v in part.data.vertices:
    v.co.x = (v.co.x - min(xs)) / (max(xs) - min(xs)) * 150.0 - 75.0
    v.co.y = (v.co.y - min(ys)) / (max(ys) - min(ys)) * 80.0 - 40.0
    v.co.z = (v.co.z - min(zs)) / (max(zs) - min(zs)) * 40.0 - 20.0
tmp = os.path.join(tempfile.mkdtemp(), "scan.obj")
part.select_set(True)
# Default axes (Forward -Z, Up Y): the file holds x 150, y 40 (up), z 80, as a scanner writing Y-up would.
bpy.ops.wm.obj_export(filepath=tmp, export_selected_objects=True, export_materials=False)
bpy.data.objects.remove(part)
bpy.ops.wm.obj_import(filepath=tmp)
ob = bpy.context.selected_objects[0]
ob.name = "scan"
bpy.context.view_layer.objects.active = ob
print("dims", tuple(round(d, 3) for d in ob.dimensions))
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv4_F07_scan_obj")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
