"""dev4 F26: a rigged character kept in a library file, brought into an empty scene.
Library (written next to the scene as char_lib.blend.gz: the bench copies only non-.blend files from the scene folder;
".blend.gz" is a file name Blender accepts as a blend file): collection "Character" with armature "Armature"
(bones Hips, Spine) and mesh "Body" (a cylinder with an Armature modifier and vertex groups, parented to the armature).
As in the question, only the mesh object Body is marked as an asset, so the asset browser offers Body alone and
dropping it brings the mesh without the rig. The scene (untitled.blend) is the base scene without the cube.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv4_F26_asset_rig")
os.makedirs(out, exist_ok=True)
bpy.data.objects.remove(bpy.data.objects["Cube"])
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)

char = bpy.data.collections.new("Character")
bpy.context.scene.collection.children.link(char)
bpy.context.view_layer.active_layer_collection = bpy.context.view_layer.layer_collection.children["Character"]
bpy.ops.object.armature_add(location=(0, 0, 0))
arm = bpy.context.active_object
arm.name = "Armature"
bpy.ops.object.mode_set(mode="EDIT")
hips = arm.data.edit_bones[0]
hips.name = "Hips"
hips.tail = (0, 0, 1)
spine = arm.data.edit_bones.new("Spine")
spine.head, spine.tail, spine.parent = (0, 0, 1), (0, 0, 2), hips
bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.mesh.primitive_cylinder_add(radius=0.4, depth=2, location=(0, 0, 1))
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.loopcut_slide(MESH_OT_loopcut={"number_cuts": 3, "edge_index": 1})
bpy.ops.object.mode_set(mode="OBJECT")
body = bpy.context.active_object
body.name = "Body"
bpy.ops.object.select_all(action="DESELECT")
body.select_set(True)
arm.select_set(True)
bpy.context.view_layer.objects.active = arm
bpy.ops.object.parent_set(type="ARMATURE_AUTO")
body.asset_mark()
print("Body mods", [(m.type, m.object.name) for m in body.modifiers], "groups", [g.name for g in body.vertex_groups])
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "char_lib.blend.gz"), copy=True)
