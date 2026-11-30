"""dev2 D13: an animation shot where the camera sits behind a wall. The red Cube (the subject) stands at the
origin; a grey Wall (6 x 0.2 x 4 m) stands between it and the Camera, which looks along +Y from 7 m away. The
camera keeps its default Clip Start (0.1 m), so F12 shows only the wall. Wall is 2.9-3.1 m from the camera, the
subject's near face 6 m.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import math
import os

import bpy

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv2_D13_wall_cam")
os.makedirs(out, exist_ok=True)
cube = bpy.data.objects["Cube"]
red = bpy.data.materials.new("Red")
red.diffuse_color = (0.8, 0.05, 0.05, 1.0)
red.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.8, 0.05, 0.05, 1.0)
cube.data.materials.clear()
cube.data.materials.append(red)

bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, -4, 1), scale=(6, 0.2, 4))
wall = bpy.context.active_object
wall.name = "Wall"
grey = bpy.data.materials.new("Concrete")
grey.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.5, 0.5, 0.5, 1.0)
wall.data.materials.append(grey)

cam = bpy.data.objects["Camera"]
cam.location = (0, -7, 1)
cam.rotation_euler = (math.radians(90), 0, 0)
light = bpy.data.objects["Light"]
light.location = (2, 2, 4)
bpy.ops.object.select_all(action="DESELECT")
cube.select_set(True)
bpy.context.view_layer.objects.active = cube
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
