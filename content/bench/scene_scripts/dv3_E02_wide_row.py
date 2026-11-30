"""dv3 E02: a very wide wall mesh "Wall" (41 x 6 vertices, x from -20 to 20 every 1 m, z from 0 to 5 every 1 m,
flat in the XZ plane at y=0) opened in Edit Mode, vertex select, nothing selected, the 3D View in Front Orthographic
zoomed out to show the whole width. The asker wants only the vertices at one height (z = 3) selected, which is
hard to box-select precisely at this width.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import math
import os

import bmesh
import bpy
from mathutils import Quaternion

bpy.data.objects.remove(bpy.data.objects["Cube"])
me = bpy.data.meshes.new("Wall")
ob = bpy.data.objects.new("Wall", me)
bpy.context.scene.collection.objects.link(ob)
bm = bmesh.new()
g = [[bm.verts.new((x - 20, 0, z)) for x in range(41)] for z in range(6)]
for z in range(5):
    for x in range(40):
        bm.faces.new((g[z][x], g[z][x + 1], g[z + 1][x + 1], g[z + 1][x]))
bm.to_mesh(me)
bm.free()
bpy.context.view_layer.objects.active = ob
ob.select_set(True)
bpy.context.scene.tool_settings.mesh_select_mode = (True, False, False)
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="DESELECT")
for a in bpy.data.screens["Layout"].areas:
    if a.type == "VIEW_3D":
        rv3d = a.spaces[0].region_3d
        rv3d.view_perspective = "ORTHO"
        rv3d.view_rotation = Quaternion((math.sqrt(0.5), math.sqrt(0.5), 0, 0))
        rv3d.view_location = (0, 0, 2.5)
        rv3d.view_distance = 60
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv3_E02_wide_row")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
