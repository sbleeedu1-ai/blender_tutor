"""dev4 F23: a rig with two actions in the NLA, as after Push Down twice.
Rig: armature "Rig" with one bone "Arm" (stands in for a character; Mixamo actions key every bone on every frame).
Track 1 (bottom) strip "Mixamo_Wave": frames 1-40, Arm rotation 0 -> 60 deg about X at 20 -> 0 at 40, location 0.
Track 2 (top) strip "Jump": the asker's own action, keyed from frame 1 (frames 1-30): rotation 0 / -45 / 0 deg,
location Z 0 / 1 / 0, keyed with I (location and rotation) as a hand pose does.
Both strips use Replace blending. Extrapolation as the NLA editor leaves it (BKE_nla_validate_state, source code: the
earliest strip Hold, a later Replace strip Hold Forward): wave Hold, Jump Hold Forward. So the top strip overrides the
wave from frame 1 on and holds after 30: the wave never plays.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import math
import os

import bpy

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv4_F23_nla_override")
os.makedirs(out, exist_ok=True)
bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.ops.object.armature_add(location=(0, 0, 0))
rig = bpy.context.active_object
rig.name = "Rig"
rig.data.bones[0].name = "Arm"
pb = rig.pose.bones["Arm"]
pb.rotation_mode = "XYZ"


def key(action_name, keys):
    rig.animation_data_create()
    act = bpy.data.actions.new(action_name)
    rig.animation_data.action = act
    for frame, rot, z in keys:
        pb.rotation_euler = (math.radians(rot), 0, 0)
        pb.location = (0, 0, z)
        pb.keyframe_insert("rotation_euler", frame=frame)
        pb.keyframe_insert("location", frame=frame)
    return act


def push_down():
    # Dope Sheet > Action Editor > Push Down (nla.action_pushdown needs the editor; same result through the API)
    ad = rig.animation_data
    act = ad.action
    track = ad.nla_tracks.new()
    track.name = act.name
    strip = track.strips.new(act.name, int(act.frame_range[0]), act)
    ad.action = None
    return strip


wave = key("Mixamo_Wave", [(1, 0, 0), (20, 60, 0), (40, 0, 0)])
s1 = push_down()
jump = key("Jump", [(1, 0, 0), (15, -45, 1), (30, 0, 0)])
s2 = push_down()
s2.extrapolation = "HOLD_FORWARD"
for s in (s1, s2):
    print(s.name, s.frame_start, s.frame_end, s.extrapolation, s.blend_type, s.action_slot)
pb.rotation_euler = (0, 0, 0)
pb.location = (0, 0, 0)
bpy.context.scene.frame_end = 120
bpy.context.scene.frame_set(20)
print("frame 20", round(math.degrees(pb.rotation_euler.x), 1), round(pb.location.z, 2))
bpy.context.scene.frame_set(1)
bpy.ops.object.select_all(action="DESELECT")
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
