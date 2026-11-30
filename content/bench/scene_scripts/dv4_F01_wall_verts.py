"""dv4 F01: a long box 'wall' (x -2..2, y -0.25..0.25, z -0.5..0.5, 8 vertices, scale applied) in Edit Mode, vertex
select, nothing selected. The asker wants new vertices on the front top edge and on the front face (a U-shaped slot
outline drawn on a screenshot of such a wall in the original post). Mesh "Wall".
Run: blender -b content/bench/scenes/base/untitled.blend --python this.py"""
import os

import bpy

cube = bpy.data.objects["Cube"]
cube.name = "Wall"
cube.data.name = "Wall"
for v in cube.data.vertices:
    v.co.x *= 2.0
    v.co.y *= 0.25
    v.co.z *= 0.5
bpy.context.view_layer.objects.active = cube
cube.select_set(True)
bpy.context.scene.tool_settings.mesh_select_mode = (True, False, False)
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="DESELECT")
out = os.path.join(os.path.dirname(bpy.data.filepath), "..", "dv4_F01_wall_verts")
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "untitled.blend"), copy=True)
