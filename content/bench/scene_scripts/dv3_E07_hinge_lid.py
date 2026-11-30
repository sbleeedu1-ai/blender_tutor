"""dv3 E07: a box "Base" (2 x 1.5 x 1 m, turned 30 degrees about Z so its edges are diagonal to the grid) with a flat
lid "Lid" (2 x 1.5 x 0.1 m, same 30 degree turn) lying on top of it. The asker wants to swing only the Lid open about
the Lid's back bottom edge (the edge it shares with the Base's top back edge) and keep the Base fixed. The Lid's origin is
its middle. Object Mode, Lid selected and active. 3D cursor at the world origin.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import math
import os

import bmesh
import bpy

bpy.data.objects.remove(bpy.data.objects["Cube"])


def box(name, sx, sy, sz, z):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = (v.co.x * sx, v.co.y * sy, v.co.z * sz)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = (0.0, 0.0, z)
    ob.rotation_euler = (0, 0, math.radians(30))
    return ob


base = box("Base", 2.0, 1.5, 1.0, 0.5)
lid = box("Lid", 2.0, 1.5, 0.1, 1.05)
bpy.ops.object.select_all(action="DESELECT")
lid.select_set(True)
bpy.context.view_layer.objects.active = lid
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv3_E07_hinge_lid")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
