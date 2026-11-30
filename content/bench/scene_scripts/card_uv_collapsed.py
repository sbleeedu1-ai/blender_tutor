"""card uv-unwrap: the base Cube with its UV map squashed to one point (every UV at 0, 0), as a mesh looks when it
was modelled without unwrapping (extruded or joined parts often end up like this): an image texture then shows as
one flat colour. The Cube's Material gets an image texture (a checker made here and packed) on Base Color so
the scene is the beginner's "my texture is one colour / smeared" situation.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "card_uv_collapsed")
os.makedirs(out, exist_ok=True)
cube = bpy.data.objects["Cube"]
for loop_uv in cube.data.uv_layers.active.data:
    loop_uv.uv = (0.0, 0.0)
img = bpy.data.images.new("checker", 64, 64)
img.generated_type = "UV_GRID"
img.pack()
mat = cube.active_material
nt = mat.node_tree
tex = nt.nodes.new("ShaderNodeTexImage")
tex.image = img
tex.location = (-400, 200)
nt.links.new(tex.outputs["Color"], nt.nodes["Principled BSDF"].inputs["Base Color"])
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
