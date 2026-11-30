"""dv2_D06_cyl_ngon (dev2 D06): a beginner's first model with a Subdivision Surface modifier on it, before Apply.
Approximates the asker's post (day 1 of a 30-day challenge; after Apply the shape looks bizarre and the vertices
crowd together into black lines; the reply: tidy the faces into quads). The asker's model is not known, so this is
the default Cylinder (32 vertices, Cap Fill Type N-Gon: each cap is one 32-sided face) with Subdivision added from
Add Modifier > Generate > Subdivision Surface (defaults: Levels Viewport 1). Subdividing an n-gon fans 32 thin
quads into one centre vertex (a 32-edge pole), the crowded lines of the post. The case's `setup` applies the
modifier, as the asker did. The Cube is removed.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=1.0, depth=2.0, location=(0, 0, 0))
ob = bpy.context.active_object  # "Cylinder"
bpy.ops.object.modifier_add(type="SUBSURF")
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv2_D06_cyl_ngon")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
