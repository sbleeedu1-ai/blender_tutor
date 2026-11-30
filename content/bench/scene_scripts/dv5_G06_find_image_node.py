"""dev5 G06: a big shader node tree on the Cube's material "Body": seven Image Texture nodes (each with its own
generated image; one is "facemap.png"), spread over a wide area with Mix, Math and Bump nodes between them, all
feeding one Principled BSDF. In the Layout screen the big 3D View is switched to the Shader Editor (the small Timeline
strip below becomes the 3D View) so the tree fills the screen; the facemap node is placed far from the others (off to the lower left), out of the first view.
Object "Cube" selected and active, Object Mode.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

cube = bpy.data.objects["Cube"]
mat = bpy.data.materials.new("Body")
cube.data.materials.clear()
cube.data.materials.append(mat)
nt = mat.node_tree
bsdf = nt.nodes["Principled BSDF"]
names = ["wood_albedo.png", "wood_rough.png", "dirt_mask.png", "scratches.png", "wood_normal.png", "facemap.png",
         "edge_wear.png"]
spots = [(-900, 400), (-900, 0), (-1500, 600), (-1500, 200), (-900, -500), (-2600, -1400), (-1500, -200)]
tex = []
for name, loc in zip(names, spots, strict=True):
    img = bpy.data.images.new(name, 16, 16)
    n = nt.nodes.new("ShaderNodeTexImage")
    n.image = img
    n.location = loc
    tex.append(n)
mix1 = nt.nodes.new("ShaderNodeMix")
mix1.data_type = "RGBA"
mix1.location = (-500, 500)
mix2 = nt.nodes.new("ShaderNodeMix")
mix2.data_type = "RGBA"
mix2.location = (-300, 300)
mul = nt.nodes.new("ShaderNodeMath")
mul.operation = "MULTIPLY"
mul.location = (-500, 0)
bump = nt.nodes.new("ShaderNodeBump")
bump.location = (-500, -400)
nmap = nt.nodes.new("ShaderNodeNormalMap")
nmap.location = (-700, -500)
L = nt.links.new
L(tex[0].outputs["Color"], mix1.inputs[6])
L(tex[2].outputs["Color"], mix1.inputs[0])
L(tex[3].outputs["Color"], mix1.inputs[7])
L(mix1.outputs[2], mix2.inputs[6])
L(tex[5].outputs["Color"], mix2.inputs[0])   # the face map masks the second mix
L(tex[6].outputs["Color"], mix2.inputs[7])
L(mix2.outputs[2], bsdf.inputs["Base Color"])
L(tex[1].outputs["Color"], mul.inputs[0])
L(tex[6].outputs["Color"], mul.inputs[1])
L(mul.outputs[0], bsdf.inputs["Roughness"])
L(tex[4].outputs["Color"], nmap.inputs["Color"])
L(nmap.outputs["Normal"], bump.inputs["Normal"])
L(tex[3].outputs["Color"], bump.inputs["Height"])
L(bump.outputs["Normal"], bsdf.inputs["Normal"])
for n in nt.nodes:
    n.select = False
nt.nodes.active = bsdf
# A window's workspace set from a background run does not stick (executed), so the Layout screen's big 3D View
# becomes the Shader Editor and the small Timeline below becomes the 3D View.
for area in bpy.data.screens["Layout"].areas:
    if area.type == "VIEW_3D":
        area.ui_type = "ShaderNodeTree"
    elif area.type == "DOPESHEET_EDITOR":
        area.ui_type = "VIEW_3D"
print("AREAS", [(a.type, a.ui_type, a.height) for a in bpy.data.screens["Layout"].areas])
print({n.name: n.image.name for n in tex})
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv5_G06_find_image_node")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
