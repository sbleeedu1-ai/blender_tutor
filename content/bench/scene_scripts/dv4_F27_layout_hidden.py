"""dev4 F27: a small scene where the asker's object is "Cube.009". The slip (pressing Numpad / with another object
selected, which puts only that object into Local View of the Layout 3D View) is replayed in the case's setup, since
local view belongs to one 3D View and needs a window. Other workspaces' 3D Views and the render are not affected.
Objects: Cube.009 at the origin, Sphere at x=3, Floor plane under both; Camera and Light from the base file.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv4_F27_layout_hidden")
os.makedirs(out, exist_ok=True)
bpy.data.objects["Cube"].name = "Cube.009"
bpy.ops.mesh.primitive_uv_sphere_add(radius=0.7, location=(3, 0, 0))
bpy.context.active_object.name = "Sphere"
bpy.ops.mesh.primitive_plane_add(size=10, location=(0, 0, -1))
bpy.context.active_object.name = "Floor"
bpy.ops.object.select_all(action="DESELECT")
print([w.name for w in bpy.data.workspaces])
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
