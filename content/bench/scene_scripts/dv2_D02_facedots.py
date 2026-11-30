"""D02 scene: the asker is in Edit Mode with Face select on, Solid shading, default overlays (Mesh Edit Mode
overlay 'Center' is off by default since Blender 4, so no dots in the face middles). A cube subdivided once
so there are several faces to look at.
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

ob = bpy.data.objects["Cube"]
bpy.context.view_layer.objects.active = ob
ob.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.mesh.subdivide(number_cuts=1)
bpy.ops.mesh.select_all(action="DESELECT")
bpy.context.scene.tool_settings.mesh_select_mode = (False, False, True)

out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv2_D02_facedots")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "cube.blend"), copy=True)
