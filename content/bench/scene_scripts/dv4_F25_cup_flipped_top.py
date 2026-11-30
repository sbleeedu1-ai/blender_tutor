"""dev4 F25: a hollow pen-holder for 3D printing (closed, manifold) whose upper part has inward-facing normals.
Made like a beginner would: 32-sided cylinder (r 1, height 2), top face inset 0.15 and extruded down 1.8 into a cup,
then the 32 rim faces on top (centre above z 1.4) flipped (Mesh > Normals > Flip),
as happens after extruding/duplicating parts by hand. A slicer shows such inside-out faces wrongly (the asker: the top
shows red in Cura and slices closed). Object "Cup" at the origin, base at z 0.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bmesh
import bpy

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv4_F25_cup_flipped_top")
os.makedirs(out, exist_ok=True)
bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=1.0, depth=2.0, location=(0, 0, 1))
cup = bpy.context.active_object
cup.name = "Cup"
bpy.ops.object.transform_apply(location=True, rotation=False, scale=False)
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_mode(type="FACE")
bpy.ops.mesh.select_all(action="DESELECT")
bpy.ops.object.mode_set(mode="OBJECT")
for p in cup.data.polygons:
    p.select = p.normal.z > 0.99
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.inset(thickness=0.15)
bpy.ops.mesh.extrude_region_move(TRANSFORM_OT_translate={"value": (0, 0, -1.8)})
bpy.ops.mesh.select_all(action="DESELECT")
bpy.ops.object.mode_set(mode="OBJECT")
for p in cup.data.polygons:
    p.select = p.center.z > 1.4
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.flip_normals()
bpy.ops.mesh.select_all(action="DESELECT")
bpy.ops.object.mode_set(mode="OBJECT")
bm = bmesh.new()
bm.from_mesh(cup.data)
print("faces", len(bm.faces), "manifold", all(e.is_manifold for e in bm.edges),
      "flipped", sum(p.center.z > 1.4 for p in cup.data.polygons))
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
print("volume", bm.calc_volume(signed=True))
bm.free()
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
