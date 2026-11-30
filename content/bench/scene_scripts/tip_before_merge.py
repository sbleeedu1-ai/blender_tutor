"""tip_one_left one step earlier: the four top corners are still there and three of them are selected,
so the bench can play the user's M > At Center and Ctrl+Z has something to undo.
Run: blender -b content/bench/scenes/tip_one_left/검.blend --python this.py"""
import bmesh
import bpy

ob = bpy.data.objects["Cube"]
bpy.ops.object.mode_set(mode="OBJECT")
bm = bmesh.new()
bmesh.ops.create_cube(bm, size=2.0)
bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=(0, 0, 0.8), plane_no=(0, 0, 1))
for v in bm.verts:
    v.select_set(v.co.z > 0.9 and not (v.co.x < 0 and v.co.y > 0))
bm.select_flush(True)
bm.to_mesh(ob.data)
bm.free()
bpy.ops.object.mode_set(mode="EDIT")
bpy.context.scene.tool_settings.mesh_select_mode = (True, False, False)
import os

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "tip_before_merge")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "검.blend"), copy=True)
