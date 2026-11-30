"""dev5 G15: a ground mound ("Ground": a flattened UV sphere tidied with a Voxel Remesh modifier and applied, which
leaves the mesh with no UV map) given the same texture set up as Node Wrangler's Principled Texture Setup makes:
Texture Coordinate (UV) -> Mapping -> three Image Texture nodes (colour, roughness, normal through a Normal Map node)
-> Principled BSDF. The images are generated grids packed in the file (stand-ins for a downloaded texture set).
The 3D View is in Material Preview, as in the asker's screenshots, so the only difference from a mesh that shows the
texture is the missing UV map: every point reads the same pixel and the ground looks like plain clay.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv5_G15_ground_no_uv")
os.makedirs(out, exist_ok=True)
bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.ops.mesh.primitive_uv_sphere_add(radius=2.0, location=(0, 0, 0), scale=(1.0, 1.0, 0.25))
ground = bpy.context.active_object
ground.name = "Ground"
bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
remesh = ground.modifiers.new("Remesh", "REMESH")
remesh.mode = "VOXEL"
remesh.voxel_size = 0.15
bpy.ops.object.modifier_apply(modifier=remesh.name)
bpy.ops.object.shade_smooth()

mat = bpy.data.materials.new("forest_leaves")
nt = mat.node_tree
bsdf = nt.nodes["Principled BSDF"]
coord = nt.nodes.new("ShaderNodeTexCoord")
coord.location = (-1100, 200)
mapping = nt.nodes.new("ShaderNodeMapping")
mapping.location = (-900, 200)
nt.links.new(coord.outputs["UV"], mapping.inputs["Vector"])
for i, (name, kind, target) in enumerate([("forest_leaves_diff", "COLOR_GRID", "Base Color"),
                                          ("forest_leaves_rough", "BLANK", "Roughness"),
                                          ("forest_leaves_nor_gl", "BLANK", "Normal")]):
    img = bpy.data.images.new(name, 256, 256)
    img.generated_type = kind
    if kind == "BLANK":
        img.generated_color = (0.5, 0.5, 1.0, 1.0) if target == "Normal" else (0.7, 0.7, 0.7, 1.0)
        img.colorspace_settings.name = "Non-Color"
    img.pack()
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    tex.location = (-600, 300 - 300 * i)
    nt.links.new(mapping.outputs["Vector"], tex.inputs["Vector"])
    if target == "Normal":
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.location = (-250, -400)
        nt.links.new(tex.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    else:
        nt.links.new(tex.outputs["Color"], bsdf.inputs[target])
ground.data.materials.append(mat)
for area in bpy.data.screens["Layout"].areas:
    if area.type == "VIEW_3D":
        area.spaces[0].shading.type = "MATERIAL"
bpy.ops.object.select_all(action="DESELECT")
ground.select_set(True)
bpy.context.view_layer.objects.active = ground
print("verts", len(ground.data.vertices), "faces", len(ground.data.polygons), "uv maps", len(ground.data.uv_layers))
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "ground.blend"), copy=True)
