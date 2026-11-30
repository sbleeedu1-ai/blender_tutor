"""Q25 scene: a plane with a leaf PNG (transparent outside the leaf) already put on it the way a beginner does:
Image Texture Color -> Principled BSDF Base Color, Alpha left unconnected, so EEVEE shows the transparent
parts as solid. The Layout timeline strip is turned into a Shader Editor so node keys have an editor to go to.
The PNG is made here (an ellipse, alpha 1 inside, white with alpha 0 outside as many exported PNGs are) and packed into the .blend.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

for ob in list(bpy.data.objects):
    if ob.type == "MESH":
        bpy.data.objects.remove(ob)

W = H = 64
img = bpy.data.images.new("leaf.png", W, H, alpha=True)
px = []
for j in range(H):
    for i in range(W):
        x, y = (i + 0.5) / W * 2 - 1, (j + 0.5) / H * 2 - 1
        inside = (x / 0.45) ** 2 + (y / 0.9) ** 2 <= 1.0
        px += [0.1, 0.5, 0.1, 1.0] if inside else [1.0, 1.0, 1.0, 0.0]
img.pixels = px
here = os.path.dirname(bpy.data.filepath)
out = os.path.join(here, "..", "leaf_plane")
os.makedirs(out, exist_ok=True)
img.filepath_raw = os.path.join(bpy.app.tempdir, "leaf.png")
img.file_format = "PNG"
img.save()
img.pack()

bpy.ops.mesh.primitive_plane_add(size=4.0, location=(0, 0, 0))
plane = bpy.context.active_object
plane.name = "Leaf"
plane.rotation_euler = (1.5708, 0, 0.8)  # stand it up facing the default camera
mat = bpy.data.materials.new("Leaf")
mat.use_nodes = True
nt = mat.node_tree
bsdf = nt.nodes["Principled BSDF"]
tex = nt.nodes.new("ShaderNodeTexImage")
tex.image = img
tex.location = (-400, 200)
nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
for n in nt.nodes:
    n.select = n in (tex, bsdf)
nt.nodes.active = bsdf
plane.data.materials.append(mat)

# A light grey world so the render shows clearly whether the leaf's surroundings are see-through.
bpy.data.worlds["World"].node_tree.nodes["Background"].inputs["Color"].default_value = (0.4, 0.4, 0.4, 1.0)
area = next(a for a in bpy.data.screens["Layout"].areas if a.type == "DOPESHEET_EDITOR")
area.type = "NODE_EDITOR"
area.ui_type = "ShaderNodeTree"
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "나뭇잎.blend"), copy=True)
