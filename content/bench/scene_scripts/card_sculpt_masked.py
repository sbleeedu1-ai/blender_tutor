"""card sculpt-mask-clear: a UV Sphere in Sculpt Mode whose upper half is masked (sculpt mask attribute
".sculpt_mask" = 1 for points with z > 0, 0 below), as after painting with the Mask brush or Box Mask and
forgetting it: brushes do nothing on the dark part. The Cube is removed.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.ops.mesh.primitive_uv_sphere_add(radius=1.0, location=(0, 0, 0))
ob = bpy.context.active_object
ob.name = "Sphere"
mask = ob.data.attributes.new(".sculpt_mask", "FLOAT", "POINT")
for v, d in zip(ob.data.vertices, mask.data, strict=True):
    d.value = 1.0 if v.co.z > 0 else 0.0
bpy.ops.object.mode_set(mode="SCULPT")
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "card_sculpt_masked")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
