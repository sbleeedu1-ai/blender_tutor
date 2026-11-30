"""D04 scene: a beginner's cup. Cylinder (32 sides, radius 1, height 2), top face Inset 0.1, then E pressed and
cancelled with right-click (the extruded copy stays in place: a duplicate inner loop joined by zero-height side
faces), then E again to push the inside down 1.8. The inner rim therefore has two edge loops at the same
place: loop A belongs to the top ring, loop B to the inner wall, with zero-height faces between them. The asker
Alt+clicked the inner rim and got loop B, which is left selected (as in the post's picture). Beveling it only
rounds down the wall.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bmesh
import bpy

for ob in list(bpy.data.objects):
    if ob.type == "MESH":
        bpy.data.objects.remove(ob)
bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=1.0, depth=2.0, location=(0, 0, 0))
ob = bpy.context.active_object
ob.name = "Cup"
bpy.ops.object.mode_set(mode="EDIT")
bpy.context.scene.tool_settings.mesh_select_mode = (False, False, True)
bm = bmesh.from_edit_mesh(ob.data)
for f in bm.faces:
    f.select_set(f.normal.z > 0.9)
bmesh.update_edit_mesh(ob.data)
bpy.ops.mesh.inset(thickness=0.1, depth=0)
bpy.ops.mesh.extrude_region_move(TRANSFORM_OT_translate={"value": (0, 0, 0)})  # E, then right-click
bpy.ops.mesh.extrude_region_move(TRANSFORM_OT_translate={"value": (0, 0, -1.8)})  # E, move down
bpy.ops.mesh.select_all(action="DESELECT")
bm = bmesh.from_edit_mesh(ob.data)
# loop B: inner-rim edges whose faces are the zero-height ones and the inner wall (not the top ring)
for e in bm.edges:
    on_rim = all(abs(v.co.z - 1) < 1e-4 and abs(v.co.xy.length - 0.9) < 0.005 for v in e.verts)
    if on_rim and e.calc_length() > 1e-4 and any(f.normal.z < 0.5 and f.calc_area() > 1e-3 for f in e.link_faces):
        e.select_set(True)
bm.select_flush_mode()
bmesh.update_edit_mesh(ob.data)
bpy.context.scene.tool_settings.mesh_select_mode = (False, True, False)

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv2_D04_cup_dup")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "cup.blend"), copy=True)
