"""dv3 E01: a rounded 'temple' patch (4x4 vertices, 3x3 faces, domed) whose middle face was deleted, leaving a
four-sided hole. The asker is in Edit Mode, vertex select, with ONE vertex of the hole selected (after undoing an F that made only a triangle;
in 5.2 F on one boundary vertex fills a triangle from its neighbouring edges). Mesh "Temple".
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bmesh
import bpy

bpy.data.objects.remove(bpy.data.objects["Cube"])
me = bpy.data.meshes.new("Temple")
ob = bpy.data.objects.new("Temple", me)
bpy.context.scene.collection.objects.link(ob)
bm = bmesh.new()
grid = [[bm.verts.new((x - 1.5, y - 1.5, 0.35 - 0.12 * ((x - 1.5) ** 2 + (y - 1.5) ** 2))) for x in range(4)] for y in range(4)]
for y in range(3):
    for x in range(3):
        if (x, y) != (1, 1):
            bm.faces.new((grid[y][x], grid[y][x + 1], grid[y + 1][x + 1], grid[y + 1][x]))
bm.to_mesh(me)
bm.free()
bpy.context.view_layer.objects.active = ob
ob.select_set(True)
bpy.context.scene.tool_settings.mesh_select_mode = (True, False, False)
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="DESELECT")
bm = bmesh.from_edit_mesh(me)
bm.verts.ensure_lookup_table()
v = [v for v in bm.verts if abs(v.co.x - 0.5) < 1e-4 and abs(v.co.y - 0.5) < 1e-4][0]
v.select_set(True)
bm.select_history.add(v)
bmesh.update_edit_mesh(me)
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv3_E01_hole_f")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
