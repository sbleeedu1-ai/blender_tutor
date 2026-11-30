"""dev5 G03: a flat 2D logo standing in the XZ plane whose object Scale Y is 0 (the asker flattened it with S Y 0
in Object Mode). With Y scale 0, extruding or moving vertices along Y in Edit Mode shows nothing and a Solidify
modifier gives no thickness (the object's scale multiplies every Y offset by 0).
Object "Logo": the letter "G" from the built-in font converted to a mesh, rotated up into XZ, rotation applied,
then scale (1, 0, 1). Object Mode, Logo selected and active. The default Cube is removed.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import math
import os

import bpy

bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.ops.object.text_add(location=(0, 0, 0), rotation=(math.pi / 2, 0, 0))
txt = bpy.context.object
txt.data.body = "G"
txt.data.size = 2.0
bpy.ops.object.convert(target="MESH")
logo = bpy.context.object
logo.name = logo.data.name = "Logo"
bpy.ops.object.transform_apply(location=False, rotation=True, scale=False)
bpy.ops.object.origin_set(type="ORIGIN_GEOMETRY", center="BOUNDS")
logo.location = (0, 0, 1)
# the asker's S Y 0 (with y already 0 everywhere it only sets the object scale)
logo.scale = (1.0, 0.0, 1.0)
xs = [(logo.matrix_world @ v.co) for v in logo.data.vertices]
print("verts", len(xs), "x", max(v.x for v in xs) - min(v.x for v in xs), "z", max(v.z for v in xs) - min(v.z for v in xs),
      "y", max(abs(v.co.y) for v in logo.data.vertices), "faces", len(logo.data.polygons))
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv5_G03_flat_logo")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
