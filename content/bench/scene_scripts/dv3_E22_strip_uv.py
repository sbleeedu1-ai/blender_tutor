"""dev3 E22: a curved plank/road ("Strip", 8 equal quads bent over 90 degrees, 1.0 x 0.6 m each) with a checker
material. The UVs come from Smart UV Project, so every quad is its own island and the checker breaks at each quad
border. The first quad is the active face (as after the learner clicked it). Object mode.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import math
import os

import bmesh
import bpy

for ob in list(bpy.data.objects):
    if ob.type == "MESH":
        bpy.data.objects.remove(ob)
N, R, H = 8, 5.0, 0.6
me = bpy.data.meshes.new("Strip")
ob = bpy.data.objects.new("Strip", me)
bpy.context.scene.collection.objects.link(ob)
bm = bmesh.new()
rows = []
step = 1.0 / R
for i in range(N + 1):
    a = i * step
    rows.append((bm.verts.new((R * math.sin(a), -R * math.cos(a) + R, 0.0)),
                 bm.verts.new((R * math.sin(a), -R * math.cos(a) + R, H))))
for i in range(N):
    bm.faces.new((rows[i][0], rows[i + 1][0], rows[i + 1][1], rows[i][1]))
bm.to_mesh(me)
bm.free()

mat = bpy.data.materials.new("Checker")
nt = mat.node_tree
chk = nt.nodes.new("ShaderNodeTexChecker")
chk.inputs["Scale"].default_value = 4.0
nt.links.new(chk.outputs["Color"], nt.nodes["Principled BSDF"].inputs["Base Color"])
me.materials.append(mat)

bpy.context.view_layer.objects.active = ob
ob.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.uv.smart_project(angle_limit=math.radians(5), island_margin=0.05)
bpy.ops.object.mode_set(mode="OBJECT")
me.polygons.active = 0
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv3_E22_strip_uv")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "strip.blend"), copy=True)
