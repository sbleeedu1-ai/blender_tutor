"""dev3 E16: hair particles that render as thin needles in EEVEE. A plane (Scalp) with 60 hair strands (length
0.8), Hair Shape Scaling already raised to 0.05 by the asker (default 0.01), black hair material, white world,
camera facing the strands. Render engine EEVEE with Render Properties > Curves > Shape = Strand (1-pixel lines
no matter the thickness), so the thickness the asker set never shows. Measured with a 640x360 render, mean luma:
EEVEE Strand 0.921 for both 0.01 and 0.05; EEVEE Strip at 0.05 0.813; Cycles at 0.05 0.798 (at 0.01 0.916).
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import math
import os

import bpy

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv3_E16_hair_needles")
os.makedirs(out, exist_ok=True)
sc = bpy.context.scene
bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.data.objects.remove(bpy.data.objects["Light"])
bpy.ops.mesh.primitive_plane_add(size=2, location=(0, 0, 0))
scalp = bpy.context.active_object
scalp.name = "Scalp"
bpy.ops.object.particle_system_add()
st = scalp.particle_systems[0].settings
st.type = "HAIR"
st.count = 60
st.hair_length = 0.8
st.radius_scale = 0.05
mat = bpy.data.materials.new("Hair")
mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0, 0, 0, 1)
scalp.data.materials.append(mat)

cam = bpy.data.objects["Camera"]
cam.location = (0, -4, 0.4)
cam.rotation_euler = (math.radians(90), 0, 0)
w = sc.world
w.use_nodes = True
w.node_tree.nodes["Background"].inputs["Color"].default_value = (1, 1, 1, 1)
w.node_tree.nodes["Background"].inputs["Strength"].default_value = 1
sc.render.resolution_x, sc.render.resolution_y = 640, 360
sc.view_settings.view_transform = "Standard"
sc.render.engine = "BLENDER_EEVEE"
sc.render.hair_type = "STRAND"
sc.eevee.taa_render_samples = 8
sc.cycles.samples = 16
sc.cycles.device = "CPU"
bpy.ops.object.select_all(action="DESELECT")
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
