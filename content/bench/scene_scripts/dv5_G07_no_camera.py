"""dev5 G07: the default scene with its Camera deleted (the asker has no camera, as in 3ds Max where F12 renders
the free perspective view), and the 3D View turned to a free perspective view from the front left, above.
Objects "Cube", "Light". F12 here stops with "No camera found in scene".
The view: view_location (0, 0, 0), distance 9, rotation from Euler (60, 0, -40) degrees. The camera a correct fix
leaves must sit where this view's eye is and look the same way (printed below and copied into the case checks).
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import math
import os

import bpy
from mathutils import Euler, Vector

bpy.data.objects.remove(bpy.data.objects["Camera"])
for area in bpy.data.screens["Layout"].areas:
    if area.type == "VIEW_3D":
        r3d = area.spaces[0].region_3d
        r3d.view_perspective = "PERSP"
        r3d.view_location = (0, 0, 0)
        r3d.view_distance = 9.0
        rot = Euler((math.radians(60), 0, math.radians(-40))).to_quaternion()
        r3d.view_rotation = rot
        # eye = view_location + rotation @ (0, 0, distance); looking along rotation @ (0, 0, -1)
        print("EYE", tuple(round(c, 4) for c in rot @ Vector((0, 0, 9.0))),
              "LOOK", tuple(round(c, 4) for c in rot @ Vector((0, 0, -1))), "LENS", area.spaces[0].lens)
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv5_G07_no_camera")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
