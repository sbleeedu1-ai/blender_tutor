"""dv2_D09_ref_front_ortho (dev2 D09): an anime-face setup as in the asker's post: a fixed eye-level Camera with an
80 mm lens looking at a head, a front reference picture (Image Empty) behind the head, and the working 3D View in
Front Orthographic (Numpad 1) with its own Focal Length set to 80 mm (the asker set it; it has no effect in an
orthographic view). The post's second viewport (the camera view on the left) is not rebuilt: the bench drives one
3D View, and that view is the one the asker works in. The head is a UV Sphere "Head", the eyebrow a flattened Cube
"Eyebrow" on its front, the reference a generated 64 px picture (no outside file). The base Cube becomes the Eyebrow.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import math
import os

import bpy
from mathutils import Quaternion

brow = bpy.data.objects["Cube"]
brow.name = "Eyebrow"
brow.location = (0.35, -0.93, 0.45)
brow.scale = (0.25, 0.04, 0.04)
bpy.ops.mesh.primitive_uv_sphere_add(radius=1.0, location=(0, 0, 0))
bpy.context.active_object.name = "Head"

img = bpy.data.images.new("face_ref", 64, 64)
img.pixels = [c for y in range(64) for x in range(64)
              for c in ((0.2, 0.2, 0.2, 1.0) if (20 < y < 24 and 8 < abs(x - 32) < 20) else (0.9, 0.8, 0.75, 1.0))]
img.pack()
bpy.ops.object.empty_add(type="IMAGE", location=(0, 3.0, 0), rotation=(math.radians(90), 0, 0))
ref = bpy.context.active_object
ref.name = "Ref"
ref.data = img
ref.empty_display_size = 2.6

cam = bpy.data.objects["Camera"]
cam.location = (0, -14.0, 0.3)  # eye height
cam.rotation_euler = (math.radians(90), 0, 0)
cam.data.lens = 80
bpy.context.scene.camera = cam

for a in bpy.data.screens["Layout"].areas:
    if a.type == "VIEW_3D":
        sp = a.spaces[0]
        sp.lens = 80
        rv3d = sp.region_3d
        rv3d.view_perspective = "ORTHO"
        rv3d.view_rotation = Quaternion((math.sqrt(0.5), math.sqrt(0.5), 0, 0))  # Numpad 1, front
        rv3d.view_location = (0, 0, 0)
        rv3d.view_distance = 4.0
bpy.ops.object.select_all(action="DESELECT")
brow.select_set(True)
bpy.context.view_layer.objects.active = brow
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv2_D09_ref_front_ortho")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
