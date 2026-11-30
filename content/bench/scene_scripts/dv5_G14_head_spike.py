"""dev5 G14: a round head blockout ("Head": a Cube cut 3 times and pushed To Sphere, so the top has one centre vertex
with four edges) with a Subdivision Surface modifier (Levels Viewport 2, Render 2) and Shade Smooth. The top centre
vertex ("정수리") stands 0.35 above where the round shape puts it, as after a stray G drag; its neighbours are where
they should be. No overlapping vertices, normals point outside, no edge or vertex crease. With Subdivision the top
shows one sharp horn, the asker's symptom. Object Mode, "Head" selected.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv5_G14_head_spike")
os.makedirs(out, exist_ok=True)
bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.ops.mesh.primitive_cube_add(size=2.0, location=(0, 0, 0))
head = bpy.context.active_object
head.name = "Head"
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.mesh.subdivide(number_cuts=3)
bpy.ops.transform.tosphere(value=1.0)
bpy.ops.mesh.select_all(action="DESELECT")
bpy.ops.object.mode_set(mode="OBJECT")
top = max(head.data.vertices, key=lambda v: v.co.z)
top.select = True
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.transform.translate(value=(0, 0, 0.35))
bpy.ops.mesh.select_all(action="DESELECT")
bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.object.shade_smooth()
mod = head.modifiers.new("Subdivision", "SUBSURF")
mod.levels = 2
mod.render_levels = 2
print("verts", len(head.data.vertices), "top", tuple(round(c, 3) for c in top.co),
      "creases", head.data.attributes.get("crease_vert"), head.data.attributes.get("crease_edge"))
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "head.blend"), copy=True)
