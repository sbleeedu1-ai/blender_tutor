"""dv3 E08: an image imported as a plane (what File > Import > Images as Planes gives): an upright plane "Poster"
(2 x 3 m, one quad, standing in the XZ plane facing -Y) with a material "PosterMat" showing a generated 64 px picture
through an Image Texture node. The asker wants the picture to have thickness and to curve (bend), like a bent card.
Object Mode, Poster active. Only the plane is one quad, so a Bend does nothing smooth until it is subdivided.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bmesh
import bpy

bpy.data.objects.remove(bpy.data.objects["Cube"])
me = bpy.data.meshes.new("Poster")
bm = bmesh.new()
vs = [bm.verts.new(p) for p in ((-1, 0, 0), (1, 0, 0), (1, 0, 3), (-1, 0, 3))]
face = bm.faces.new(vs)
uv = bm.loops.layers.uv.new("UVMap")
for loop, (u, v) in zip(face.loops, ((0, 0), (1, 0), (1, 1), (0, 1)), strict=False):
    loop[uv].uv = (u, v)
bm.to_mesh(me)
bm.free()
ob = bpy.data.objects.new("Poster", me)
bpy.context.scene.collection.objects.link(ob)

img = bpy.data.images.new("poster_img", 64, 96)
img.pixels = [c for y in range(96) for x in range(64) for c in ((0.9, 0.2, 0.2, 1.0) if (x // 8 + y // 8) % 2 else (0.95, 0.9, 0.8, 1.0))]
img.pack()
mat = bpy.data.materials.new("PosterMat")
nt = mat.node_tree
tex = nt.nodes.new("ShaderNodeTexImage")
tex.image = img
nt.links.new(tex.outputs["Color"], nt.nodes["Principled BSDF"].inputs["Base Color"])
me.materials.append(mat)
bpy.ops.object.select_all(action="DESELECT")
ob.select_set(True)
bpy.context.view_layer.objects.active = ob
cam = bpy.data.objects["Camera"]
cam.location = (6, -6, 3)
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv3_E08_image_plane")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
