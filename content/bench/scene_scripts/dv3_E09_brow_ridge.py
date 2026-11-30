"""dv3 E09: an eyebrow blocked out as a low wedge "Brow" (triangular prism, 2 m long, 0.3 m wide, 0.15 m high: 6 vertices,
5 faces, the top ridge is the edge at z = 0.15) with a Subdivision Surface modifier (levels 2). Subdivision rounds the
ridge off (top drops to about 0.08 m), but the asker wants the eyebrow's top edge to stay sharp (crisp ridge)
while the rest stays smooth. Object Mode, Brow active.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bmesh
import bpy

bpy.data.objects.remove(bpy.data.objects["Cube"])
me = bpy.data.meshes.new("Brow")
bm = bmesh.new()
a = [bm.verts.new((x, y, z)) for x in (-1.0, 1.0) for y, z in ((-0.15, 0.0), (0.15, 0.0), (0.0, 0.15))]
lf, rt = a[:3], a[3:]
bm.faces.new((lf[0], lf[2], lf[1]))
bm.faces.new((rt[0], rt[1], rt[2]))
bm.faces.new((lf[0], lf[1], rt[1], rt[0]))
bm.faces.new((lf[1], lf[2], rt[2], rt[1]))
bm.faces.new((lf[2], lf[0], rt[0], rt[2]))
bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
bm.to_mesh(me)
bm.free()
ob = bpy.data.objects.new("Brow", me)
bpy.context.scene.collection.objects.link(ob)
bpy.context.view_layer.objects.active = ob
ob.select_set(True)
sm = ob.modifiers.new("Subdivision", "SUBSURF")
sm.levels = 2
sm.render_levels = 2
bpy.ops.object.shade_smooth()
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv3_E09_brow_ridge")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
