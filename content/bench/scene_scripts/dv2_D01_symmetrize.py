"""D01 scene, one step before the asker's mistake: a cube subdivided into a 4x4 grid per side (a stand-in for
a symmetric model, exactly mirrored on X with a vertex row on x = 0). On the -X side the asker pulled a 3x3
patch of vertices outward (x -1 -> -1.4, a bump like an ear) and now wants the +X side to match. The case's
setup replays the mistake: select the bump patch on -X AND the matching patch on +X, then Mesh > Symmetrize
(-X to +X). That deletes the selected +X vertices (their faces go too) and adds a mirrored copy of the
selected -X part that is not joined to the rest, so the +X side shows a hole.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

ob = bpy.data.objects["Cube"]
bpy.context.view_layer.objects.active = ob
ob.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.mesh.subdivide(number_cuts=3)
bpy.ops.mesh.select_all(action="DESELECT")
bpy.ops.object.mode_set(mode="OBJECT")
for v in ob.data.vertices:  # select the -X patch (what the user would box-select) and pull it out on X
    v.select = v.co.x < -0.99 and abs(v.co.y) < 0.51 and abs(v.co.z) < 0.51
bpy.ops.object.mode_set(mode="EDIT")
bpy.context.scene.tool_settings.mesh_select_mode = (True, False, False)
bpy.ops.transform.translate(value=(-0.4, 0, 0))
bpy.ops.mesh.select_all(action="DESELECT")

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv2_D01_symmetrize")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "model.blend"), copy=True)
