"""dv4 F02: a cylinder (24 sides, radius 1, depth 2) whose side has three horizontal rings (z -0.5, 0, 0.5), so each
column is four quads. One vertical side edge, at (0, -1) between z 0 and 0.5, carries an extra vertex in its middle
(z 0.25), so the two side faces next to it are 5-sided although they look like the others (a stray subdivide).
A loop cut hovered on that row stops at those two faces. Edit Mode, vertex select, nothing selected. Mesh "Cylinder".
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bmesh
import bpy

bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=1.0, depth=2.0, location=(0, 0, 0))
ob = bpy.context.active_object
bm = bmesh.new()
bm.from_mesh(ob.data)
side = [e for e in bm.edges if abs(e.verts[0].co.z - e.verts[1].co.z) > 1.9]
bmesh.ops.subdivide_edges(bm, edges=side, cuts=3, use_grid_fill=True)
stray = [e for e in bm.edges if abs(e.verts[0].co.x) < 1e-4 and abs(e.verts[1].co.x) < 1e-4
         and e.verts[0].co.y < -0.99 and e.verts[1].co.y < -0.99
         and {round(e.verts[0].co.z, 3), round(e.verts[1].co.z, 3)} == {0.0, 0.5}]
assert len(stray) == 1, stray
bmesh.ops.subdivide_edges(bm, edges=stray, cuts=1)
bm.to_mesh(ob.data)
bm.free()
print("faces by size", sorted({len(p.vertices) for p in ob.data.polygons}), len(ob.data.vertices))
bpy.context.scene.tool_settings.mesh_select_mode = (True, False, False)
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="DESELECT")
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv4_F02_cyl_ngon_loop")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
