"""D05 scene: a thin single-layer cap (like a hair or helmet shell, as in the post's picture): the top half of a
UV sphere (32 segments) with its open edge extruded down 1.0 and scaled in to 0.8, so the lower wall leans
inward; the front (-Y) part of the bottom edge is lifted into an arch. A Solidify modifier (Simple, thickness
0.1, offset -1) is on it, as the asker tried first: because the lower wall leans, the vertex normals on the
bottom edge tilt down, so the rim faces Solidify adds are tilted instead of level.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bmesh
import bpy

for ob in list(bpy.data.objects):
    if ob.type == "MESH":
        bpy.data.objects.remove(ob)
bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=1.0, location=(0, 0, 0))
ob = bpy.context.active_object
ob.name = "Cap"
bm = bmesh.new()  # box-select the lower half, X > Vertices; then Alt+click the open edge loop
bm.from_mesh(ob.data)
bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z < -1e-4], context="VERTS")
for f in bm.faces:
    f.select = False
for e in bm.edges:
    e.select = all(abs(v.co.z) < 1e-4 for v in e.verts)
for v in bm.verts:
    v.select = abs(v.co.z) < 1e-4
bm.to_mesh(ob.data)
bm.free()
print("HALF", len(ob.data.vertices))
bpy.ops.object.mode_set(mode="EDIT")
bpy.context.scene.tool_settings.mesh_select_mode = (True, False, False)
# E Z -1 then S 0.8 on the open edge (two loops of side wall so the lean is gradual)
bpy.ops.mesh.extrude_region_move(TRANSFORM_OT_translate={"value": (0, 0, -0.5)})
bpy.ops.transform.resize(value=(0.95, 0.95, 1))
bpy.ops.mesh.extrude_region_move(TRANSFORM_OT_translate={"value": (0, 0, -0.5)})
bpy.ops.transform.resize(value=(0.84, 0.84, 1))
bm = bmesh.from_edit_mesh(ob.data)
for v in bm.verts:  # lift the front of the bottom edge into an arch (G Z with proportional editing, done exactly)
    if abs(v.co.z + 1.0) < 1e-4 and v.co.y < 0:
        v.co.z += 0.3 * (-v.co.y / v.co.xy.length) ** 2
bm.select_flush(False)
for v in bm.verts:
    v.select_set(False)
bm.select_flush(False)
bmesh.update_edit_mesh(ob.data)
bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.object.shade_smooth()
mod = ob.modifiers.new("Solidify", "SOLIDIFY")  # Add Modifier > Generate > Solidify
mod.thickness = 0.1
mod.offset = -1.0

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv2_D05_cap_solidify")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "cap.blend"), copy=True)
