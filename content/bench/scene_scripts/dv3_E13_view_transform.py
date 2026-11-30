"""dev3 E13: a flat orange-red emission surface rendered with the default view transform (AgX), so the picture's
color is not the color the asker picked (they compare the PNG with the same color in Photoshop/Illustrator).
A 6x6 plane (material Orange, Emission color sRGB (0.90, 0.40, 0.10), Strength 1) fills the whole camera frame
(camera straight above), so the mean of the rendered picture is the color the picture shows.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv3_E13_view_transform")
os.makedirs(out, exist_ok=True)

bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.data.objects.remove(bpy.data.objects["Light"])
bpy.ops.mesh.primitive_plane_add(size=6, location=(0, 0, 0))
plane = bpy.context.active_object
plane.name = "Panel"

mat = bpy.data.materials.new("Orange")
nt = mat.node_tree
for n in list(nt.nodes):
    nt.nodes.remove(n)
emi = nt.nodes.new("ShaderNodeEmission")
outn = nt.nodes.new("ShaderNodeOutputMaterial")
srgb = (0.90, 0.40, 0.10)
lin = [((c + 0.055) / 1.055) ** 2.4 if c > 0.04045 else c / 12.92 for c in srgb]
emi.inputs["Color"].default_value = (*lin, 1.0)
emi.inputs["Strength"].default_value = 1.0
nt.links.new(emi.outputs["Emission"], outn.inputs["Surface"])
plane.data.materials.append(mat)

cam = bpy.data.objects["Camera"]
cam.location = (0, 0, 4)
cam.rotation_euler = (0, 0, 0)
sc = bpy.context.scene
sc.render.resolution_x, sc.render.resolution_y = 640, 360
sc.eevee.taa_render_samples = 8
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
