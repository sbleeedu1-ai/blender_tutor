"""dev2 D15: a game accessory brought into Blender that shows up all black. Like many game accessories it carries
a black outline made as an inverted hull: a copy of the mesh, pushed out 3 cm along the normals (Shrink/Fatten)
with its normals flipped, using the material Outline, inside the same object Accessory as the yellow body
(material Body). The game draws only front faces, so there the hull shows only at the silhouette; Blender draws
back faces by default, so the hull's near side covers the body. The 3D View is in Material Preview.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import math
import os

import bpy

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv2_D15_ugc_outline")
os.makedirs(out, exist_ok=True)
bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.ops.mesh.primitive_uv_sphere_add(radius=0.8, location=(0, 0, 0))
acc = bpy.context.active_object
acc.name = "Accessory"
bpy.ops.object.shade_smooth()

body = bpy.data.materials.new("Body")
body.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.9, 0.6, 0.05, 1.0)
outline = bpy.data.materials.new("Outline")
outline.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.0, 0.0, 0.0, 1.0)
outline.diffuse_color = (0.0, 0.0, 0.0, 1.0)
acc.data.materials.append(body)
acc.data.materials.append(outline)

bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.mesh.duplicate()
bpy.ops.transform.shrink_fatten(value=0.03)
bpy.ops.mesh.flip_normals()
acc.active_material_index = 1
bpy.ops.object.material_slot_assign()
bpy.ops.mesh.select_all(action="DESELECT")
bpy.ops.object.mode_set(mode="OBJECT")
acc.active_material_index = 0

cam = bpy.data.objects["Camera"]
cam.location = (0, -3.5, 0.3)
cam.rotation_euler = (math.radians(85), 0, 0)
for area in bpy.data.screens["Layout"].areas:
    if area.type == "VIEW_3D":
        area.spaces[0].shading.type = "MATERIAL"
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
