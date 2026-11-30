"""dev3 E21: a Cube ("Crate") with a material whose Image Texture node (a packed 64x64 orange brick tile with black
grout lines, so the corner pixel is black) feeds Base Color. The mesh has no UV map (the UV Maps list is empty, as
after pressing "-" there), so every pixel looks up the image's corner and the crate renders black although the
image thumbnail looks right. Object Mode, Material Preview not needed (the check renders with the scene camera).
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

cube = bpy.data.objects["Cube"]
cube.name = "Crate"
S = 64
img = bpy.data.images.new("brick_tile.png", S, S, alpha=False)
px = []
for y in range(S):
    for x in range(S):
        grout = (y % 16 < 2) or ((x + (8 if (y // 16) % 2 else 0)) % 32 < 2)
        px.extend((0.0, 0.0, 0.0, 1.0) if grout else (0.85, 0.35, 0.12, 1.0))
img.pixels = px
img.pack()

mat = bpy.data.materials.new("Brick")
nt = mat.node_tree
tex = nt.nodes.new("ShaderNodeTexImage")
tex.image = img
tex.interpolation = "Closest"
nt.links.new(tex.outputs["Color"], nt.nodes["Principled BSDF"].inputs["Base Color"])
cube.data.materials.clear()
cube.data.materials.append(mat)
while cube.data.uv_layers:
    cube.data.uv_layers.remove(cube.data.uv_layers[0])
print("UVS", len(cube.data.uv_layers))
bpy.ops.object.select_all(action="DESELECT")
cube.select_set(True)
bpy.context.view_layer.objects.active = cube
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv3_E21_no_uv_black")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "crate.blend"), copy=True)
