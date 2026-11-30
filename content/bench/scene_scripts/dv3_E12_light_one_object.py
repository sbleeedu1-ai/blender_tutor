"""dev3 E12: two balls and one point light in EEVEE; the asker wants the light to shine on Ball A only.
Ball A at x=-1.5, Ball B at x=+1.5, point light (Light, 1000 W) between and above them. Render engine EEVEE.
No light linking set up yet.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import math
import os

import bpy

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv3_E12_light_one_object")
os.makedirs(out, exist_ok=True)
bpy.data.objects.remove(bpy.data.objects["Cube"])
for name, x in (("Ball A", -1.5), ("Ball B", 1.5)):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.8, location=(x, 0, 0))
    bpy.context.active_object.name = name
    bpy.ops.object.shade_smooth()
light = bpy.data.objects["Light"]
light.location = (0, -1.5, 3)
light.data.energy = 1000
cam = bpy.data.objects["Camera"]
cam.location = (0, -9, 1)
cam.rotation_euler = (math.radians(84), 0, 0)
bpy.ops.object.select_all(action="DESELECT")
bpy.context.view_layer.objects.active = None
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
