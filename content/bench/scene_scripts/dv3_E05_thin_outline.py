"""dv3 E05: a cartoon outline made the usual 'inverted hull' way: a UV sphere "Ball" with the yellow material Body
(slot 1) and the black material Outline (slot 2, Backface Culling already on), and a Solidify modifier with Flip
Normals on, Material Offset 1 and Even Thickness on, but Thickness only 0.002 m, so the shell is thinner than a
pixel and no outline shows. 3D View in Material Preview, EEVEE, light grey world, camera close on the ball.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import math
import os

import bpy

bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.ops.mesh.primitive_uv_sphere_add(radius=1.0, location=(0, 0, 0), segments=48, ring_count=24)
ball = bpy.context.active_object
ball.name = "Ball"
bpy.ops.object.shade_smooth()
body = bpy.data.materials.new("Body")
body.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.9, 0.6, 0.05, 1.0)
outline = bpy.data.materials.new("Outline")
outline.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0, 0, 0, 1)
outline.diffuse_color = (0, 0, 0, 1)
outline.use_backface_culling = True
ball.data.materials.append(body)
ball.data.materials.append(outline)
sol = ball.modifiers.new("Solidify", "SOLIDIFY")
sol.thickness = 0.002
sol.offset = 1.0
sol.use_flip_normals = True
sol.use_even_offset = True
sol.material_offset = 1
world = bpy.data.worlds["World"]
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.8, 0.8, 0.8, 1)
cam = bpy.data.objects["Camera"]
cam.location = (0, -3.3, 0)
cam.rotation_euler = (math.radians(90), 0, 0)
bpy.context.scene.camera = cam
bpy.context.scene.render.engine = "BLENDER_EEVEE"
for area in bpy.data.screens["Layout"].areas:
    if area.type == "VIEW_3D":
        area.spaces[0].shading.type = "MATERIAL"
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv3_E05_thin_outline")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
