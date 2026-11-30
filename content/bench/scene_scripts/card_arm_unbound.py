"""card armature-automatic-weights: a beginner's first rig before binding. "Body" is a tall cylinder (radius 0.5,
height 4, base on the floor) cut into 8 rings so it can bend; "Armature" has two connected bones up its middle
(Bone 0-2 m, Bone.001 2-4 m). They are not parented and Body has no vertex groups, so posing the armature
leaves the mesh behind. The Cube is removed so the two objects are the scene. Object Mode, nothing selected.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bmesh
import bpy

bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.5, depth=4.0, location=(0, 0, 2.0))
body = bpy.context.active_object
body.name = "Body"
bm = bmesh.new()
bm.from_mesh(body.data)
side = [e for e in bm.edges if abs(e.verts[0].co.z - e.verts[1].co.z) > 1.0]
bmesh.ops.subdivide_edges(bm, edges=side, cuts=7, use_grid_fill=True)
bm.to_mesh(body.data)
bm.free()

bpy.ops.object.armature_add(location=(0, 0, 0))
arm = bpy.context.active_object
arm.name = "Armature"
bpy.ops.object.mode_set(mode="EDIT")
b0 = arm.data.edit_bones[0]
b0.head, b0.tail = (0, 0, 0), (0, 0, 2.0)
b1 = arm.data.edit_bones.new("Bone.001")
b1.head, b1.tail = (0, 0, 2.0), (0, 0, 4.0)
b1.parent = b0
b1.use_connect = True
bpy.ops.object.mode_set(mode="OBJECT")
for ob in bpy.context.view_layer.objects:
    ob.select_set(False)
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "card_arm_unbound")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
