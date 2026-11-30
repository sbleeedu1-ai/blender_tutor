"""dv3 E04: a pavilion built as two arrays along a rising straight Curve ("Path", 25 degrees up, 10 m long).
"Roof" = a slab (1 m module, sitting on the curve) and "Pillars" = a thin cylinder hanging 2 m below it (top on the
curve), each with Array (count 10, constant offset 1 m) then Curve modifier. The Curve modifier turns the pillar about
the curve like the roof, so every pillar leans 25 degrees. The asker wants the roof to follow the rising curve but the
pillars to stand straight up and down, still under the roof. Materials: Roof, Pillar.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import math
import os

import bmesh
import bpy

bpy.data.objects.remove(bpy.data.objects["Cube"])
th = math.radians(25)
L = 10.0
# the curve: two Bezier points on a straight line (vector handles), 10 m long
cu = bpy.data.curves.new("Path", "CURVE")
cu.dimensions = "3D"
sp = cu.splines.new("BEZIER")
sp.bezier_points.add(1)
for p, s in zip(sp.bezier_points, (0.0, L), strict=False):
    p.co = (s * math.cos(th), 0, s * math.sin(th))
    p.handle_left_type = p.handle_right_type = "VECTOR"
path = bpy.data.objects.new("Path", cu)
bpy.context.scene.collection.objects.link(path)

roof_m = bpy.data.materials.new("Roof")
roof_m.diffuse_color = (0.6, 0.2, 0.1, 1)
pil_m = bpy.data.materials.new("Pillar")
pil_m.diffuse_color = (0.8, 0.8, 0.7, 1)


def make(name, mat, build):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    build(bm)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def slab(bm):
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = (v.co.x + 0.5, v.co.y * 1.2, v.co.z * 0.1 + 0.05)


def pillar(bm):
    bmesh.ops.create_cone(bm, cap_ends=True, segments=12, radius1=0.08, radius2=0.08, depth=2.0)
    for v in bm.verts:
        v.co = (v.co.x + 0.5, v.co.y, v.co.z - 1.0)


roof = make("Roof", roof_m, slab)
pil = make("Pillars", pil_m, pillar)
for ob in (roof, pil):
    ar = ob.modifiers.new("Array", "ARRAY")
    ar.count = 10
    ar.use_relative_offset = False
    ar.use_constant_offset = True
    ar.constant_offset_displace = (1.0, 0, 0)
    cm = ob.modifiers.new("Curve", "CURVE")
    cm.object = path
    cm.deform_axis = "POS_X"
bpy.ops.object.select_all(action="DESELECT")
pil.select_set(True)
bpy.context.view_layer.objects.active = pil
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv3_E04_array_curve_pillars")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
