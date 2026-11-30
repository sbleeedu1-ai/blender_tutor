"""dev3 E15: a small house for a game engine. After unwrapping UVs the asker saw in the engine that some walls
are see-through and the railing is black: those faces point inward (flipped normals), which the engine's
back-face culling and lighting show; Blender's Solid view hides it.
Scene: House = box walls (2 x 2 x 1.6) + 4-sided pyramid roof (joined, 14 faces); the front wall (y = -1) and the
two roof faces on the +x and -x sides were flipped. Railing = a long flat box in front of the house, every face
flipped (so the whole object is inside out). Both objects have a UV map (Smart UV Project).
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bmesh
import bpy

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv3_E15_house_flipped")
os.makedirs(out, exist_ok=True)
bpy.data.objects.remove(bpy.data.objects["Cube"])

bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0.8))
house = bpy.context.active_object
house.name = "House"
house.scale = (2, 2, 1.6)
bpy.ops.object.transform_apply(scale=True)
bpy.ops.mesh.primitive_cone_add(vertices=4, radius1=1.6, radius2=0, depth=1.0, location=(0, 0, 2.1))
roof = bpy.context.active_object
roof.rotation_euler = (0, 0, 0.7853981634)
bpy.ops.object.transform_apply(rotation=True)
bpy.ops.object.select_all(action="DESELECT")
house.select_set(True)
roof.select_set(True)
bpy.context.view_layer.objects.active = house
bpy.ops.object.join()

bm = bmesh.new()
bm.from_mesh(house.data)
bm.faces.ensure_lookup_table()
flip = []
for f in bm.faces:
    c = f.calc_center_median()
    if f.normal.y < -0.99 and c.z < 1.6:
        flip.append(f)  # front wall
    elif c.z > 1.6 and abs(c.x) > 0.3 and abs(c.y) < 0.3:
        flip.append(f)  # roof sides on +x / -x
bmesh.ops.reverse_faces(bm, faces=flip)
bm.to_mesh(house.data)
bm.free()

bpy.ops.mesh.primitive_cube_add(size=1, location=(0, -1.6, 0.35))
rail = bpy.context.active_object
rail.name = "Railing"
rail.scale = (2.2, 0.06, 0.25)
bpy.ops.object.transform_apply(scale=True)
bm = bmesh.new()
bm.from_mesh(rail.data)
bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
bm.to_mesh(rail.data)
bm.free()

for ob in (house, rail):
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project()
    bpy.ops.mesh.select_all(action="DESELECT")
    bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.object.select_all(action="DESELECT")
print("faces", len(house.data.polygons), len(rail.data.polygons), "flipped", len(flip))
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
