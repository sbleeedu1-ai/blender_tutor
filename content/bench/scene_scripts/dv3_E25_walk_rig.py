"""dev3 E25: a small character (tube body skinned to a 2-bone Armature) with a 24-frame bending motion keyed on
the bones. The learner wants it in Unity and wonders whether the motion must be rendered first. Nothing is
exported yet; the bench answers are the export (glTF or FBX with the armature and the animation).
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import math
import os

import bpy

for ob in list(bpy.data.objects):
    if ob.type == "MESH":
        bpy.data.objects.remove(ob)

bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.25, depth=2.0, location=(0, 0, 1.0))
body = bpy.context.active_object
body.name = "Body"
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.mesh.subdivide(number_cuts=4)
bpy.ops.object.mode_set(mode="OBJECT")

arm = bpy.data.armatures.new("Rig")
rig = bpy.data.objects.new("Rig", arm)
bpy.context.scene.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
bpy.ops.object.select_all(action="DESELECT")
rig.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
lower = arm.edit_bones.new("Lower")
lower.head, lower.tail = (0, 0, 0.0), (0, 0, 1.0)
upper = arm.edit_bones.new("Upper")
upper.head, upper.tail = (0, 0, 1.0), (0, 0, 2.0)
upper.parent = lower
upper.use_connect = True
bpy.ops.object.mode_set(mode="OBJECT")

bpy.ops.object.select_all(action="DESELECT")
body.select_set(True)
rig.select_set(True)
bpy.context.view_layer.objects.active = rig
bpy.ops.object.parent_set(type="ARMATURE_AUTO")

scn = bpy.context.scene
scn.frame_start, scn.frame_end = 1, 24
bpy.ops.object.mode_set(mode="POSE")
pb = rig.pose.bones["Upper"]
pb.rotation_mode = "XYZ"
for frame, deg in ((1, 0), (12, 40), (24, 0)):
    pb.rotation_euler = (math.radians(deg), 0, 0)
    pb.keyframe_insert("rotation_euler", frame=frame)
bpy.ops.object.mode_set(mode="OBJECT")
scn.frame_set(1)
bpy.ops.object.select_all(action="DESELECT")
rig.select_set(True)
bpy.context.view_layer.objects.active = rig
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv3_E25_walk_rig")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "character.blend"), copy=True)
