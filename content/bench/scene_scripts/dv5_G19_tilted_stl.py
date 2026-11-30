"""dev5 G19: a downloaded STL part (a cartoon eye: a flat disc, radius 1, 0.3 thick, 32 sides) that sits on a slant.
The slant is baked into the mesh: the disc was rotated (25, -15, 10 degrees XYZ), the rotation applied, written to
STL and imported again, so the object "eye" has no rotation (Rotation 0, 0, 0) and Alt+R / Apply Rotation change
nothing, as with the asker's download. Its flat back faces (0.15 behind the centre along the disc axis) are what
must end up flat on the print bed. Object Mode, "eye" selected.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import math
import os
import tempfile

import bpy
from mathutils import Euler, Vector

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv5_G19_tilted_stl")
os.makedirs(out, exist_ok=True)
bpy.data.objects.remove(bpy.data.objects["Cube"])
rot = Euler((math.radians(25), math.radians(-15), math.radians(10)), "XYZ")
bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=1.0, depth=0.3, location=(0.6, -0.4, 0.9), rotation=rot)
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
tmp = os.path.join(tempfile.mkdtemp(), "eye.stl")
bpy.ops.wm.stl_export(filepath=tmp, export_selected_objects=True)
bpy.data.objects.remove(bpy.context.active_object)
bpy.ops.wm.stl_import(filepath=tmp)
eye = bpy.context.active_object
n = rot.to_matrix() @ Vector((0, 0, 1))
print("name", eye.name, "rot", tuple(eye.rotation_euler), "faces", len(eye.data.polygons),
      "axis", tuple(round(c, 4) for c in n), "dims", tuple(round(d, 3) for d in eye.dimensions))
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "eye.blend"), copy=True)
