"""Q40: a small character rig that the bench setup exports to FBX the way another program would
(bones along X instead of Blender's Y), then deletes, so the answer has a "bought" FBX to import.
Only the .blend is copied into a run, so the FBX is made during setup (export_scene.fbx, Primary Bone Axis X).
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

for ob in list(bpy.data.objects):
    if ob.type == "MESH":
        bpy.data.objects.remove(ob)

arm = bpy.data.armatures.new("Rig")
rig = bpy.data.objects.new("Rig", arm)
bpy.context.scene.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
rig.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
chain = [  # name, head, tail, parent
    ("Hips", (0, 0, 1.0), (0, 0, 1.3), None),
    ("Spine", (0, 0, 1.3), (0, 0, 1.6), "Hips"),
    ("Neck", (0, 0, 1.6), (0, 0, 1.8), "Spine"),
    ("Arm.L", (0.15, 0, 1.55), (0.55, 0, 1.45), "Spine"),
    ("Forearm.L", (0.55, 0, 1.45), (0.9, -0.1, 1.35), "Arm.L"),
    ("Leg.L", (0.1, 0, 1.0), (0.12, 0.05, 0.5), "Hips"),
    ("Shin.L", (0.12, 0.05, 0.5), (0.12, 0, 0.05), "Leg.L"),
]
for name, head, tail, parent in chain:
    b = arm.edit_bones.new(name)
    b.head, b.tail = head, tail
    if parent:
        b.parent = arm.edit_bones[parent]
        b.use_connect = tuple(arm.edit_bones[parent].tail) == tuple(b.head)
bpy.ops.object.mode_set(mode="OBJECT")

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "fbx_char")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "캐릭터.blend"), copy=True)
