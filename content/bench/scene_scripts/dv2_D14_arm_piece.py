"""dev2 D14: a first rig for a blocky game character. Armature with bone Torso (0,0,0)-(0,0,1.2) and bone Arm
(0.35,0,1.1)-(1.1,0,1.1) whose parent is Torso (not connected), so the bone hierarchy is right. Body (a box, x up
to 0.3) was parented to the armature with Ctrl+P > With Automatic Weights and deforms. Arm (a box x 0.35-1.05 at
z 1.1) is a separate object made a child of Body with Ctrl+P > Object; the asker gave it a vertex group named
Arm (all weights 1) but it has no Armature modifier, so posing the bones leaves it where it is.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv2_D14_arm_piece")
os.makedirs(out, exist_ok=True)
bpy.data.objects.remove(bpy.data.objects["Cube"])

bpy.ops.object.armature_add(location=(0, 0, 0))
rig = bpy.context.active_object
rig.name = "Armature"
bpy.ops.object.mode_set(mode="EDIT")
eb = rig.data.edit_bones
torso = eb["Bone"]
torso.name = "Torso"
torso.head, torso.tail = (0, 0, 0), (0, 0, 1.2)
arm = eb.new("Arm")
arm.head, arm.tail = (0.35, 0, 1.1), (1.1, 0, 1.1)
arm.parent = torso
arm.use_connect = False
bpy.ops.object.mode_set(mode="OBJECT")

bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 0.6), scale=(0.6, 0.4, 1.2))
body = bpy.context.active_object
body.name = "Body"
bpy.ops.object.transform_apply(scale=True)
bpy.ops.object.select_all(action="DESELECT")
body.select_set(True)
rig.select_set(True)
bpy.context.view_layer.objects.active = rig
bpy.ops.object.parent_set(type="ARMATURE_AUTO")

bpy.ops.object.select_all(action="DESELECT")
bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.7, 0, 1.1), scale=(0.7, 0.16, 0.16))
piece = bpy.context.active_object
piece.name = "Arm"
bpy.ops.object.transform_apply(scale=True)
vg = piece.vertex_groups.new(name="Arm")
vg.add(range(len(piece.data.vertices)), 1.0, "REPLACE")
piece.select_set(True)
body.select_set(True)
bpy.context.view_layer.objects.active = body
bpy.ops.object.parent_set(type="OBJECT", keep_transform=True)

bpy.ops.object.select_all(action="DESELECT")
rig.select_set(True)
bpy.context.view_layer.objects.active = rig
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
