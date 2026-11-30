"""dv4 F06: two posts (cylinders radius 0.3, height 2) at x -3 and x +3 (y 0, z 1), both selected, Post.R active,
Object Mode, Pivot Median Point, Affect Only Locations off. The asker wants both to come toward the middle along X by
the same distance at once. Objects "Post.L", "Post.R".
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

bpy.data.objects.remove(bpy.data.objects["Cube"])
for name, x in (("Post.L", -3.0), ("Post.R", 3.0)):
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.3, depth=2.0, location=(x, 0, 1))
    ob = bpy.context.active_object
    ob.name = ob.data.name = name
for ob in bpy.data.objects:
    ob.select_set(ob.name.startswith("Post"))
bpy.context.view_layer.objects.active = bpy.data.objects["Post.R"]
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv4_F06_two_posts")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
